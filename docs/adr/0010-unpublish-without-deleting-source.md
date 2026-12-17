# Unpublish removes a listing from the catalog, not its source

A **Broker** may remove a **Listing** from the **Catalog** without deleting the source document. The **Listing** stays on that broker's private list and is no longer searchable by **Investor**s. Deleting the source still removes the **Listings** that came from it, as in [ADR 0006](0006-listings-enter-catalog-on-publish.md).

## Considered Options

- Removing a **Listing** from the **Catalog** also deletes its source.