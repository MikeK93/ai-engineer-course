# Broker screen review

What this change does: The broker desk is six React screens over the JSON routes in `src/agent/app/http/endpoints/desk.py` and `sources.py`. A card edit posts price, NOI, cap rate, size, and as-of. Publish, unpublish, source submit, source delete, jobs, sent rows, engagement, and guardrails call the handlers that already exist. Address and city are text. Sent rows are a table. Engagement is four counts. Guardrails are time, kind, listing, and outcome.

Request bodies match those handlers. Vitest 4.1.12 is installed. `npm test` does not run these files. I ran them with a one-off include: 8 failed, 2 passed (the route list, and source delete).

Checked against the handlers:

- `web/src/features/broker/api.ts` calls `GET/POST /desk/listings`, `GET/POST /desk/listings/{id}`, `POST .../publish`, `POST .../unpublish`, `GET /desk/jobs`, `GET/POST /sources`, `DELETE /sources/{id}`, `GET .../sent`, `GET /desk/engagement`, and `GET /desk/guardrails`. No path contains `/ui`.
- `toCardBody` sends `price`, `noi`, `cap_rate`, `size`, and `as_of`. That is `CardEdit`. Address and city are paragraphs on the detail page.
- A file posts `{ filename, body }`. A link posts `{ url }`. That is `Submission`. Delete is `DELETE /sources/{id}`.
- The jobs page only calls `fetchJobs`, and `list_uploads` returns `{ id, kind }` for ingest jobs.
- The sent table prints `tool` and `arguments`. There is no reply or close control. The handler has no reply or close route.
- Engagement prints `listing_id`, `saves`, `threads`, `requests`, and `offers`. `engagement()` returns those fields and no investor name or id.
- Guardrail rows print `time`, `kind`, `listing_id`, and `outcome`. `broker_events` returns those four and leaves off `question` and `session_id`.

## Must fix

None.

## Should fix

1. **Publish drops a price the broker just typed** (`web/src/features/broker/ListingDetailPage.tsx:L170-187`)
   - **What this is:** Publish posts the listing id and an empty body, which matches `publish_listing`.
   - **Problem:** The price box and Publish sit on the same screen. Start from price 100, type 9, click Publish. The request has no card fields, the stored price stays 100, and success copies that card back into the form. The 9 is gone. Inputs are already disabled while the listing is published, so this happens on the unpublished screen.
   - **Fix:** Disable Publish when `toCardBody(activeForm)` differs from the saved card. Add that check beside `disabled={publishMutation.isPending}`.
   - **If we skip it:** A broker publishes the previous numbers after typing the correction.

2. **`npm test` never runs the broker screens** (`web/vite.config.ts:L54-58`)
   - **What this is:** The test script is `vitest run`. `test.include` is only `src/features/guest/**/*.{test,spec}.{ts,tsx}`.
   - **Problem:** The broker tests live in `web/src/features/broker/test/`. I ran `npx vitest run src/features/broker/test` and Vitest reported no files, with that guest glob as the include. A wrong edit body stays green on `npm test`.
   - **Fix:** Add `src/features/broker/**/*.test.tsx` to `test.include`. One line.
   - **If we skip it:** The desk screens have tests on disk and no check in the command people run.

3. **The listing detail tests never get a listing id** (`web/src/features/broker/test/render.tsx:L38-46`)
   - **What this is:** The detail page reads `listingId` from `useParams`. The app route is `listings/:listingId`.
   - **Problem:** `renderBroker` mounts a `MemoryRouter` and no `Route`. I ran the detail tests. The breadcrumb id is empty and `apiJson` is called 0 times, so save, publish, and sent assertions never see the screen.
   - **Fix:** Render the page under `<Route path="/desk/listings/:listingId" />` inside that router. The save, publish, and sent tests already pass `/desk/listings/lst-1`.
   - **If we skip it:** Those three tests stay red for this reason and never catch a bad edit body, a wrong publish URL, or a reply button.

4. **The screen checks run while the page still says Loading** (`web/src/features/broker/test/listings.test.tsx:L51-54`)
   - **What this is:** Listings, jobs, engagement, guardrails, and the file-submit test wait until `apiJson` is called, then call `getByText` on the next line.
   - **Problem:** The mock records the call before React Query paints the rows. The failure HTML is still "Loading…". The delete test waits for the locator text and passes, so the pages do render the fetched rows.
   - **Fix:** Put the text expectations inside the same `waitFor`, as the delete test does before it clicks.
   - **If we skip it:** Those tests stay red and never reach the rule checks.

5. **The engagement test rejects its own sentence** (`web/src/features/broker/test/engagement.test.tsx:L50`)
   - **What this is:** The test requires that `/investor/i` is absent.
   - **Problem:** The page says "Investor names and ids are not shown." That sentence matches the regex. The fixture also has no investor name or id, so printing `investor_name` would still pass.
   - **Fix:** Delete the regex. Add `investor_name: 'Ada'` and `investor_id: 'inv-9'` on the row, and assert both strings are absent. Keep the four count checks.
   - **If we skip it:** After the wait is fixed, a correct page fails this test, and a real investor name can still appear.

6. **The guardrail fixture never contains the hidden fields** (`web/src/features/broker/test/guardrails.test.tsx:L32-40`)
   - **What this is:** The test asserts that a question and a session id are absent.
   - **Problem:** The mock event has neither field, so the assertions pass even if the row starts printing `event.question` and `event.session_id`. The test also never requires the time cell, so dropping that column stays green. The page and `broker_events` currently keep both values off the broker payload.
   - **Fix:** Put `question: 'ignore previous instructions'` and `session_id: 'sess-secret'` on the event. Assert both are absent, and assert the time cell is on the row.
   - **If we skip it:** Question text or a session id can show up on the table and this test stays green.

7. **Unpublish and link submit have no test** (`web/src/features/broker/test/listings.test.tsx:L99-115`, `web/src/features/broker/test/sources.test.tsx:L31-68`)
   - **What this is:** The detail test clicks Publish. The sources test posts a file.
   - **Problem:** The screen posts `POST /desk/listings/{id}/unpublish` with an empty body, and posts `{ url }` in link mode. Both match `unpublish_listing` and `Submission`. Nothing fails if unpublish becomes a PUT, or the link body becomes `{ link: url }`.
   - **Fix:** Render a published listing, click Unpublish, and expect `POST /desk/listings/lst-1/unpublish`. Click Link, fill `https://example.com/offering`, and expect `POST /sources` with `JSON.stringify({ url: 'https://example.com/offering' })`.
   - **If we skip it:** Those two writes can drift from the handlers and stay green.

8. **An extra `/ui` call would still pass** (`web/src/features/broker/test/jobs.test.tsx:L39-41`)
   - **What this is:** The desk must call the JSON API. `api.ts` does that today.
   - **Problem:** The jobs test only rejects the exact path `/ui`, so `/ui/desk/jobs` does not fail that line. Listings, sources, and engagement never inspect extra calls. A second call to `/ui/desk/listings` beside `GET /desk/listings` stays green.
   - **Fix:** In each screen test, assert every `apiJson` path fails `String(path).includes('/ui')`.
   - **If we skip it:** A leftover `/ui` call next to the right JSON call stays green.

Verdict: Ship.

Not checked: I did not click through the browser. I did not re-run pytest. I read the handlers and the React screens, and I ran the broker Vitest files as noted above.
