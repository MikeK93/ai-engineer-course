What this change does: The guest catalog is two React screens. Search calls `GET /search` and paints one row per object in `listings`. The card calls `GET /listings/{id}` and, on a 404, shows the error text from the API. Load assumed: one local server and a short catalog, the size of a class demo.

## Checked

- The data calls are `GET /search` and `GET /listings/{id}` (`web/src/features/guest/queries.ts`). `apiJson` is called with no method, so the browser sends GET. Those strings do not contain `/ui`. The `@/components/ui` imports are the local button, card, and table components.
- Search renders `data.listings` and has no built-in property list. An empty `listings` array shows "No published listings matched."
- A missing or unpublished listing is one handler result: HTTP 404 and `{"error": "not found"}` (`src/agent/app/http/endpoints/search.py`). `parseApiError` copies `error` onto `Error.message`. The card prints that message. It does not render a stand-in address.
- Success keys are `id`, `address`, `city`, `price`, `noi`, `cap_rate`, `size`, `as_of`. Search wraps them as `{"listings": [...]}`. The card returns the object. `PublicListing` uses those same names. Empty numbers are JSON `null` (finding 1).
- The tests mount the real screens with Testing Library (`render`, `screen`, a memory router). `npm test` is `vitest run`. This review ran it: 2 files, 4 tests, all passed.
- Those tests fail if a screen loads from `/ui` or skips the call. Search waits for "1 Main St", which exists only on the mock payload, then asserts exactly one `apiJson` call, the path `/search`, and that no call path matches `/ui`. The query test asserts a path starting with `/search?q=`. The card waits for "1 Main St" and asserts `/listings/lst-austin`. The 404 test waits for the rejected text "not found" and asserts that "1 Main St" is absent. One hole remains: the card tests do not count calls, so a second call to `/ui` beside the real GET still passes (finding 5).

## Must fix

1. **Empty price, NOI, cap rate, size, and as-of show up as zero** (`web/src/features/guest/format.ts:L9-L22`, `web/src/features/guest/types.ts:L2-L11`)
   - **What this is:** The handler copies each card field from the listing, including empties (`src/agent/app/http/endpoints/search.py:L15-L20`). On the listing, those five fields are optional (`src/agent/domain/listing.py:L33-L38`). Publish only flips `published` (`src/agent/core/listings.py:L41-L45`). A source that has an address and a city and no numbers is stored with those fields empty (`src/agent/core/listings.py:L104-L113`).
   - **Problem:** A published row can come back as `"price": null` (and the same for `noi`, `cap_rate`, `size`, and `as_of`). `PublicListing` types the numbers as required `number` and `as_of` as required `string`. `formatPrice(null)`, `formatNoi(null)`, and `formatSize(null)` render `$0` and `0 sq ft`. `formatCapRate(null)` renders `0.00%`. A blank as-of renders as an empty "as of". A guest reading the catalog sees a real price of zero. The same row with a stored price of `0` looks identical. The four passing tests all use filled numbers, so this stays green.
   - **Fix:** In `format.ts`, return a dash when the value is `null`, using `value == null` so a real `0` still formats as `$0`. Do that in `formatPrice`, `formatNoi`, `formatCapRate`, and `formatSize`, and format `as_of` the same way at the two places that print it (`SearchPage.tsx` and `ListingCardPage.tsx`). In `types.ts`, type the four numbers as `number | null` and `as_of` as `string | null`. Leave the Python handler as it is.
   - **If we skip it:** A listing the broker has not priced yet shows as free, with 0% cap rate and 0 sq ft, on both the search table and the card.

## Should fix

2. **Back leaves the previous words in the search box** (`web/src/features/guest/SearchPage.tsx:L32-L33`)
   - **What this is:** The box is React state copied from the `q` query once, on first render. The table follows `q` on every render.
   - **Problem:** Search Austin, then Dallas, then press Back. The URL and the table are Austin. The box still says Dallas. Pressing Search again submits Dallas and replaces the Austin rows. No test walks Back.
   - **Fix:** After `q` is read, sync the box whenever `q` changes: `useEffect(() => { setDraft(q) }, [q])`. Typing still works, because typing does not change `q`.
   - **If we skip it:** Back shows one city's rows beside another city's query, and the next submit throws away the rows the user just returned to.

3. **The cap rate on the card is a different number from the one search compares** (`web/src/features/guest/format.ts:L17-L19`, `src/agent/core/catalog_filters.py:L54-L57`)
   - **What this is:** Stored cap rate is a ratio. `0.08` means 8 percent. The card multiplies by 100 and prints `8.00%`. `GET /search` turns the typed text into a number and compares that number to the stored ratio. The parser keeps the digits and does not treat `%` (`src/agent/core/catalog_filters.py:L69-L73`). The filter tests pin `cap rate 0.08`.
   - **Problem:** A guest who sees `8.00%` and types `cap rate 8%` sends `GET /search?q=cap+rate+8%`. The filter stores `8`. `8` does not equal `0.08`, so that listing is left out and the table says nothing matched. `cap rate 0.08` finds it. Price does not have this trap: `$1,500,000` on the screen and `price $1,500,000` in the box are the same digits.
   - **Fix:** Where the filter records `cap_rate`, divide by 100 when the typed slice contains `%`. Two lines. Add one assertion that `catalog_filters("cap rate 8%")` is `{"cap_rate": 0.08}`. Leave the card printing `8.00%`. A query with no percent sign stays on the raw ratio, which is what the existing filter test locks.
   - **If we skip it:** Searching the cap rate printed on the card returns an empty catalog.

4. **`npm test` never runs the auth, investor, broker, or admin tests** (`web/vite.config.ts:L54-L58`, `web/package.json:L11`)
   - **What this is:** `npm test` is `vitest run` with no extra config. Vitest then uses `test.include` in `web/vite.config.ts`: `src/features/guest/**/*.{test,spec}.{ts,tsx}`.
   - **Problem:** That glob is only the guest folder. This run executed 2 files and 4 tests. The other 17 test files sit on disk and did not run: 1 auth, 5 investor, 6 broker, 5 admin. Auth, investor, and admin have no second Vitest config. Broker tests run only when someone passes `--config web/_broker.vitest.config.ts`, and the npm script does not. This review did not change the config.
   - **Fix:** Delete the `include` line. Vitest's default pattern then runs every `*.test.tsx` under `web/`. One line.
   - **If we skip it:** A broken sign-in, investor, broker, or admin screen still produces a green `npm test`.

5. **The card tests allow a second call to `/ui`** (`web/src/features/guest/ListingCardPage.test.tsx:L40-L53`)
   - **What this is:** The success test asserts `apiJson` was called with `/listings/lst-austin`. The 404 test asserts the error text and the absence of the sample address.
   - **Problem:** Neither test asserts a call count, and neither rejects a path that contains `/ui`. The success test still passes if the screen calls `/listings/lst-austin` and also calls `/ui`. The 404 test never reads the path. Search already locks this with `toHaveBeenCalledTimes(1)` and a `/ui` check on every call.
   - **Fix:** In both card tests, after the screen has settled, assert one call and reject any path matching `/ui`, the same two checks as `SearchPage.test.tsx`. In the 404 test, also assert `/listings/lst-hidden`.
   - **If we skip it:** A card change that keeps the real GET and adds a `/ui` call stays green.

Verdict: fix 1 first.
