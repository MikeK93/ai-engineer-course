# Brokers correct listing card fields before publish

Before publish, a **Broker** may correct a **Listing**'s card fields—price, NOI, cap rate, size, and as-of date—while the source document text stays read-only. After publish the desk form stays frozen until the **Listing** is unpublished ([ADR 0012](0012-unpublish-reopens-listing-card-edits.md)). Re-submitting the same source document refreshes extracted fields on that listing without taking it out of the **Catalog** ([ADR 0016](0016-reupload-refreshes-listing.md)).

## Considered Options

- The only fix is to delete the source and upload again.