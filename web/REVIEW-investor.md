# Investor screens

What this change does: The investor pages talk to the JSON and SSE routes for watchlist, ask, listing threads, sessions, confirm, and jobs. A second save of the same listing stays one row. Ask posts the question and shows `answer` and `stop`. Confirm is a button on `POST /sessions/{id}/confirm`. Sessions show the listing name and a waiting flag. Jobs can start `listing-batch` and `shortlist-compare`, and the list hides ingest.

Checked against the handlers. These match, so they are not findings:

- No investor fetch uses `/ui`. Imports of `@/components/ui` are the component folder.
- Watchlist is `GET /watchlist` and `POST /watchlist` with `{listing_id}`. The response is `{listing_ids}`. The page collapses duplicate ids, and the store keeps one row per investor and listing.
- Ask is `POST /ask` with `{question}`. The page shows `stop`, and `answer` when it is present. The page has no confirm call, so a sentence in the question cannot confirm.
- The thread opens with `POST /listings/{id}/thread` and then `POST /sessions/{id}/ask` with `{question}`.
- Allow, Deny, empty `{}`, and `{close: true}` are buttons. Empty and close clear the card on the server. Leaving the page does not call confirm.
- `GET /sessions` rows use `session_id`, `name`, and `waiting`. The page shows the name and a waiting badge.
- Jobs post `{questions}` and `{properties: [{name, rent, area}]}`, read `{job_id}`, and list `{jobs: [{id, kind}]}`. Kinds other than `listing-batch` and `shortlist-compare` are hidden. The handler already omits ingest.
- Extra SSE fields (`unverified`, `cached`) are ignored. That is not a field-name mismatch. See finding 5.

## Must fix

1. **Allow runs a write the card never shows** (`web/src/features/investor/ConfirmCard.tsx`, `src/agent/app/http/endpoints/sessions.py`)
   - **What this is:** After a listing thread proposes `submit_offer` or `request_more_details`, the investor gets a confirm card. Allow posts `{allow: true}` to `POST /sessions/{id}/confirm`, and the server runs the stored tool.
   - **Problem:** The card text is only "Confirmation required". A stored card can be `submit_offer` with price `900000` and terms `all cash`. The investor never sees the tool or those arguments. `GET /sessions` returns `session_id`, `name`, and `waiting` only, and the SSE frames leave arguments off the wire, so the screen has nothing else to render.
   - **Fix:** When `list_sessions` has a waiting card, add `tool` and `arguments` from `session_store.card()`. Render those two fields on `ConfirmCard`. Leave the SSE frames as they are. Update the exact dict in `tests/agent/test_investor_sessions.py` for the waiting row.
   - **If we skip it:** Allow sends an offer the investor did not read.

2. **The Draft block does not show the stream draft** (`web/src/features/investor/sse.ts`, `web/src/features/investor/ListingThreadPage.tsx`)
   - **What this is:** The listing thread reads `POST /sessions/{id}/ask` and is supposed to show draft text from that stream.
   - **Problem:** `consumeSseAsk` returns only after the body ends. Until then the Draft block stays empty, so a long answer shows "Streaming…" and a blank box. When the body ends, the page sets Draft from `done.answer` whenever that string exists. The listing stream can emit `The `, clear it for a tool call, then emit `price is 2.`, while the `done` answer is `The price is 2.`. The Draft block shows `The price is 2.`. The draft text `price is 2.` is never shown.
   - **Fix:** Call `setDraft` from the read loop on `draft_delta` and `draft_clear`. When the stream ends, leave that text in the Draft block. Show `done.answer` only in the answer section.
   - **If we skip it:** The investor waits on a blank draft, and the Draft label shows the final answer.

## Should fix

3. **Labels are not tied to the inputs** (`web/src/components/ui/form.tsx`)
   - **What this is:** Ask, watchlist, thread, and jobs put a `FormLabel` next to the field.
   - **Problem:** The label has no `htmlFor`, and the control does not get the same `id`. The input has no accessible name. I ran the investor tests: Ask, watchlist, and jobs fail with "Found a label … however no form control was found associated to that label." Typing still reaches the field if the investor clicks the box.
   - **Fix:** In `FormItem`, create one id. Set `htmlFor` on `FormLabel` and `id` on the control. One change covers every investor form.
   - **If we skip it:** Screen readers get an unnamed box, and the form tests cannot find the fields.

4. **The investor tests do not run, and they fail when they do** (`web/vite.config.ts`, `web/src/features/investor/testUtils.tsx`, `web/src/features/investor/SessionsPage.test.tsx`)
   - **What this is:** Each investor screen has a React test that renders the page. `npm test` uses Vitest.
   - **Problem:** `vite.config.ts` includes only `src/features/guest/**/*.{test,spec}.{ts,tsx}`. `vitest list src/features/investor` prints nothing, so these tests have not run. With that include overridden, all 6 tests fail. Ask, watchlist, and jobs fail on finding 3. The thread test mounts the page on a `*` route, so `useParams()` has no `listingId` and the screen shows "Missing listing id in the URL" instead of opening the thread. The real route `listings/:listingId/thread` is fine. The sessions test waits until `GET /sessions` is called, then looks for the address while the page still says "Loading…". The names show up on the next render.
   - **Fix:** Add `src/features/investor/**/*.{test,spec}.{ts,tsx}` to the Vitest `include` list. Render the thread test on `listings/:listingId/thread`. In the sessions test, wait for the address text, not only for the mock call.
   - **If we skip it:** `npm test` stays green while these screens are untested, and the tests that exist do not prove the thread or the session list.

5. **A flagged answer looks like a normal one** (`web/src/features/investor/sse.ts`, `web/src/features/investor/ListingThreadPage.tsx`)
   - **What this is:** The stream's `done` event includes `stop`, `answer`, `unverified`, and `cached`.
   - **Problem:** The parser keeps `stop` and `answer` and drops the other two. When the citation check still fails, `unverified` is true and the thread shows the answer with no mark. A cache hit is `cached: true` with no draft deltas, and the screen does not say it was cached.
   - **Fix:** Read `unverified` and `cached` off the `done` payload and show one line for each when it is true.
   - **If we skip it:** The investor treats an unverified answer as a checked one.

6. **A blank batch still starts a job** (`web/src/features/investor/JobsPage.tsx`)
   - **What this is:** Listing batch splits the textarea on newlines and posts `{questions}` to `POST /jobs/listing-batch`.
   - **Problem:** The form only requires the raw string to be non-empty. A line of spaces passes that check, then every line is trimmed away. The page posts `{questions: []}`. The handler accepts it and creates a job with total 0, which finishes with no work.
   - **Fix:** If the trimmed list is empty, set a form error and return before `mutate`.
   - **If we skip it:** Start batch on a blank line adds a job that did nothing.

7. **`useConfirmCard` is unused** (`web/src/features/investor/queries.ts`)
   - **What this is:** `ConfirmCard` posts confirm with its own mutation. `useConfirmCard` does the same post and is never called.
   - **Problem:** Two confirm paths have to be kept in step. Only the component path runs.
   - **Fix:** Delete `useConfirmCard` and the unused `ConfirmBody` import. About 10 lines.
   - **If we skip it:** The next confirm change can land in the hook nobody calls.

## Verdict

Verdict: fix 1 and 2 first.

Lean: -10 lines possible.

Not checked: no browser pass. The Python investor suite was read, not re-run. Guest, auth, broker, and admin screens were left alone.

## Recheck

Verdict: approve.

1. A waiting `GET /sessions` row copies `tool` and `arguments` from `session_store.card()`. The quiet listing row is name and `waiting: false`. The plain session is `session_id` only. `ConfirmCard` prints the tool and the argument object above the buttons. Allow posts `{allow: true}` to `POST /sessions/{id}/confirm`. The thread test asks "Yes, I allow the offer." and the only confirm call is the later button.

2. `draft_delta` appends to Draft and `draft_clear` empties it inside the read loop, before `consumeSseAsk` returns. The thread test shows `price is 2.` while that promise is still open. After the body ends, that draft stays. `done.answer` (`The price is 2.`) is the paragraph under Stop.

Should-fixes 3–7 were not rechecked. Reported `npm test` (30) and pytest (5) were not re-run.
