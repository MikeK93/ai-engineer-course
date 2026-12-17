# Listing Desk

Brokers turn source documents into listings and publish them into one shared catalog. Guests and investors search that catalog. Investors can save a listing, ask about it, and confirm a more-details request or an offer. Admins create every account and review safety events.

Terms match `GLOSSARY.md` (People and catalog).

## Roles

| Role | Who | Lands on |
| --- | --- | --- |
| Guest | A person with no account | Search |
| Investor | A user who reads the catalog and acts on listings | Search |
| Broker | A user who owns listings. A different person from an admin | Their listings |
| Admin | A user who provisions accounts and reviews guardrails | Guardrails |

A person signs in with the username and password an admin set. There is no self-signup. Each role stays in its own pages. A guest who opens a signed-in page is sent to sign-in. A signed-in person who opens another role's page is sent home.

## Pages

**Catalog** (guest and investor)

| Page | Intent |
| --- | --- |
| Search `/search` | Filter published listings by city, price, cap rate, or size. This is a catalog filter, not a question to the agent. |
| Listing card `/listings/:id` | Read one published listing: address, city, price, NOI, cap rate, size, as-of. A missing or unpublished listing is absent. An investor can save it or open its thread. |

**Investor**

| Page | Intent |
| --- | --- |
| Watchlist `/watchlist` | The listings this investor has saved. One row per listing. |
| Ask `/ask` | A question answered with a citation or an abstain. It does not propose a more-details request or an offer. |
| Listing thread `/listings/:id/thread` | One session for this investor and this listing. Chat about that listing. The only place a turn can end in confirm. |
| Sessions `/sessions` | This investor's listing threads, and whether one is waiting on confirm. |
| Jobs `/jobs`, `/jobs/:id` | Start a listing-batch (many questions) or a shortlist compare, and read that job. Ingest jobs stay off this list. |

**Broker desk** `/desk`

| Page | Intent |
| --- | --- |
| Listings `/desk/listings` | This broker's listings, published and unpublished. |
| Listing `/desk/listings/:id` | Correct the card (price, NOI, cap rate, size, as-of), publish or unpublish, and read sent requests and offers. |
| Sources `/desk/sources` | Add a source document by file or by one link, and delete a source. |
| Ingest jobs `/desk/jobs` | Extraction jobs from this broker's submissions. |
| Engagement `/desk/engagement` | Per listing: saves, threads, detail requests, and offers. Counts only. Investor names and ids stay off the page. |
| Guardrails `/desk/guardrails` | Safety events on this broker's listings: time, kind, listing, outcome. |

**Admin** `/admin`

| Page | Intent |
| --- | --- |
| Users `/admin/users` | Create a user with a username, a password, and one role: investor, broker, or admin. |
| Jobs `/admin/jobs` | Every job in the system. |
| Guardrails `/admin/guardrails` | Every safety event, including the question that triggered it. |
| Session `/admin/sessions/:id` | The transcript for one event. Opened from that event. Email, phone, and tax id stay masked. |

## Use cases

1. **Provision.** An admin creates an investor, a broker, or another admin. That person signs in and lands on their home page.
2. **Bring a listing in.** A broker submits a file or a link. The link is fetched once. At most ten submissions per broker per UTC day. Extraction adds listings to that broker's private list, each tied to the source. The catalog does not change.
3. **Correct and publish.** Before publish, the broker sets price, NOI, cap rate, size, and as-of. Source text stays as submitted. Publish puts that listing in the catalog and freezes the card.
4. **Find a listing.** A guest or investor searches the catalog and opens a card. The same street address may appear twice when two brokers each own a listing.
5. **Save.** An investor saves a listing onto their watchlist. Saving it again keeps one row.
6. **Ask in general.** An investor asks a question that is not tied to one listing. The answer cites or abstains. It does not ask them to confirm a write.
7. **Ask on a listing.** An investor opens the thread for one listing. Exactly one thread exists for that investor and that listing. The agent may propose a more-details request or an offer. The turn ends, and a confirm card stays until that investor allows or denies it. The card shows the action and its terms. Allow records it for the owning broker. Deny records nothing.
8. **Read what was sent.** The owning broker sees each allowed request and offer as a read-only record. They do not reply and do not close it. Engagement shows how many saves, threads, requests, and offers a listing has, without naming the investor.
9. **Take a listing down.** Unpublish removes it from the catalog and leaves it on the broker's list. The card can be edited again. The source stays. Deleting the source removes the listings that came from it.
10. **Review a guardrail.** A blocked question, a masked personal detail, or an untrusted quote is an event. The broker sees the event on their own listings, without the question and without the session. The admin sees every event, the question, and the transcript. Investors have no guardrail page.
