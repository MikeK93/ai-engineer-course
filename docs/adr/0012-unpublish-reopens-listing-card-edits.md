# Unpublish reopens listing card edits

When a **Broker** removes a **Listing** from the **Catalog** ([ADR 0010](0010-unpublish-without-deleting-source.md)), the card fields—price, NOI, cap rate, size, and as-of date—become editable again; publishing freezes them as in [ADR 0009](0009-broker-edits-listing-card-before-publish.md). Source document text stays read-only ([ADR 0009](0009-broker-edits-listing-card-before-publish.md)), and unpublish does not delete the source ([ADR 0010](0010-unpublish-without-deleting-source.md)).

## Considered Options

- An unpublished **Listing** stays frozen until its source is deleted.