# An admin publishes listings from sources they submitted

An **Admin** who submits a **Source Document** owns the **Listings** drawn from it, the same way a **Broker** owns theirs. That **Admin** publishes those listings into the **Catalog**, which is what makes them searchable, and may correct the card first as in [ADR 0009](0009-broker-edits-listing-card-before-publish.md). Extraction still does not publish ([ADR 0006](0006-listings-enter-catalog-on-publish.md)). Another account cannot publish them.

## Considered Options

- Leave an admin's uploads unpublished until a broker is assigned the listing.
- Publish automatically when an admin's ingest finishes.
