# Listings enter the catalog only when published

Investors search one shared catalog. A listing appears there only when its owner publishes it ([ADR 0014](0014-admin-publishes-listings-they-ingested.md)); extraction alone does not publish a listing. Re-submitting the same source document updates that listing in place and does not change whether it is published ([ADR 0016](0016-reupload-refreshes-listing.md)). Removing the source document removes the listings that came from it.

## Considered Options

- Extracted listings are immediately searchable.