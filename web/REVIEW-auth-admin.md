# Auth and admin screen review

Verdict: **changes requested**

## What these screens do

Sign-in posts a form to `/login` and keeps username and role. Create user posts JSON to `/users` and shows username and role. Jobs, guardrails, and one transcript read `/admin/jobs`, `/admin/guardrails`, and `/admin/sessions/{id}`. The transcript route is opened from an event. There is no page that lists every session.

Vitest 4.1.12 is installed. `npm test` does not run these files. `npx vitest list` shows only the two guest tests. I ran the auth and admin tests by adding them to the include list: jobs and the route table passed; sign-in, create user, guardrails, and the transcript failed.

## Must fix

1. **Refresh and new tabs hit the API instead of the screen** (`web/vite.config.ts`)
   - **What this is:** Sign-in, create user, jobs, guardrails, and the transcript use the same paths as the JSON API (`/login`, `/users`, `/admin/...`). The dev server forwards every one of those paths to the API.
   - **Problem:** A refresh, a bookmark, or "open in new tab" on a guardrail session link sends a document request. The API answers with JSON (or `{"error":"admin required"}`). The React screen does not load. Clicking around inside an already open app still works, because that click never asks the server for the document.
   - **Fix:** In `buildApiProxy`, skip the proxy when the request wants HTML. If `Accept` contains `text/html`, return `/index.html`. Leave every other request, including `fetch` (`Accept: */*`), on the API.
   - **If we skip it:** Opening `/admin/jobs` or a session link in a new tab shows raw JSON.

2. **Labels are not tied to the inputs** (`web/src/components/ui/form.tsx`)
   - **What this is:** Sign-in and create user put a label above each box through `FormLabel` and `FormControl`.
   - **Problem:** The label has no `for` attribute. The input id is a separate Base UI id (`base-ui-_r_0_`). Clicking the label does not focus the box. The tests look the box up by its label and throw `no form control was found associated to that label` before they check `/login` or `/users`. I ran both tests; both fail there. The role `<select>` on create user has the same split.
   - **Fix:** In the shared form helper, give each row one id, set `htmlFor` on the label, and put that id on the input or select. `FormControl` is a wrapping `div` today, so the id has to be copied onto the child. Sign-in and create user already use this helper, so those two pages need no extra markup.
   - **If we skip it:** The login and create-user tests stay red, and their endpoint checks never run.

3. **`npm test` never runs these tests** (`web/vite.config.ts`)
   - **What this is:** The Vitest `include` list decides which files `npm test` runs.
   - **Problem:** The list is only `src/features/guest/**/*.{test,spec}.{ts,tsx}`. A screen that called `/ui`, or skipped `/login` and `/admin/jobs`, would leave `npm test` green. The jobs test and the route-table test do lock those checks, and they passed when I ran them directly. The other four tests are also outside the list.
   - **Fix:** Add `src/features/auth/**/*.test.tsx` and `src/features/admin/**/*.test.tsx` to `include`. Leave investor and broker out until those suites are finished.
   - **If we skip it:** The auth and admin checks are not part of the normal test run.

4. **Guardrail and transcript tests reject a correct mask** (`web/src/features/admin/AdminGuardrailsPage.test.tsx`, `web/src/features/admin/AdminSessionPage.test.tsx`)
   - **What this is:** Both tests check that `[EMAIL]` is on screen, then check the request URL.
   - **Problem:** `getByText('[EMAIL]')` matches only an element whose entire text is `[EMAIL]`. The screens show the full masked sentence, which is what they should show. I ran both tests. The guardrail cell is `ignore previous instructions email [EMAIL] phone [PHONE]`. The transcript is `Email [EMAIL] or call [PHONE] about tax.` and `Contact [EMAIL], [PHONE].` The URL checks on the next lines never run. The raw address `ada.lovelace@example.com` is absent from both pages.
   - **Fix:** Use `toHaveTextContent('[EMAIL]')` on `guardrail-question` and on `session-messages`. A `getByText(/\[EMAIL\]/)` query also matches every parent of that text and throws "found multiple elements".
   - **If we skip it:** These two tests stay red on a correct screen, so they do not guard `/admin/guardrails` or `/admin/sessions/{id}`.

## Should fix

5. **Secret checks use text the mock never returns** (`web/src/features/admin/CreateUserPage.test.tsx`, `web/src/features/admin/AdminJobsPage.test.tsx`, `web/src/features/admin/AdminGuardrailsPage.test.tsx`, `web/src/features/admin/AdminSessionPage.test.tsx`)
   - **What this is:** The tests assert that a raw key, a job question, an upload body, or a raw email is absent from the page.
   - **Problem:** Those strings are not on the mock payload. Rendering the whole JSON body would still pass. The screens themselves only print username and role, job id and kind, the stored question, and message content.
   - **Fix:** Put the forbidden value on the mock (`api_key` on the create-user body, `questions` and `upload` on a job, a raw email beside a question that already contains `[EMAIL]`) and keep the absence check. The current screens would still pass.
   - **If we skip it:** A later change can print a key or a raw email and these assertions stay green.

## Checked, and the handlers match

- **Login.** `postLogin` sends `application/x-www-form-urlencoded` with `username` and `password`. `POST /login` reads those two fields. `setSession` writes `username` and `role`. The cookie is HttpOnly and is not copied into the store.
- **Create user.** The JSON body is `username`, `password`, and `role`. Role values are `Investor`, `Broker`, and `Admin`, the same three values as Python `Role`. `NewUser` sets `extra=forbid` and accepts those three fields. The success panel prints `username` and `role`.
- **Jobs.** `GET /admin/jobs` with no body. The table columns are id and kind. `AdminJobsPage.test.tsx` passed, including the check that the path is `/admin/jobs`.
- **Guardrails.** `GET /admin/guardrails`. The question cell prints `event.question` as stored. A session link is rendered only when `session_id` is present, and it points at `/admin/sessions/{session_id}`.
- **Transcript.** `GET /admin/sessions/{id}` from the route param. The only session route is `/admin/sessions/:sessionId`. `routes.test.tsx` passed. Admin nav has Create user, All jobs, and Guardrails.
- **Paths.** These screens call `/login`, `/users`, `/admin/jobs`, `/admin/guardrails`, and `/admin/sessions/{id}`. The `ui` imports are the component folder `@/components/ui`.

## Not checked

Guest, investor, and broker screens. The Python app does not serve the built SPA, so the proxy finding is the Vite dev server (`npm run dev`), which is how this shell is meant to be opened.
