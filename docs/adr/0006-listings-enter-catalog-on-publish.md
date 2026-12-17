# Listings enter the catalog only when published

Investors search one shared catalog. A listing appears there only when its owner publishes it ([ADR 0014](0014-admin-publishes-listings-they-ingested.md)); extraction or a new upload alone does not add or replace a published listing. Removing the source document removes the listings that came from it.

## Considered Options

- Extracted listings are immediately searchable.