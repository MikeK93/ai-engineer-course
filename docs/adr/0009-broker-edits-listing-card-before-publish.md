# Brokers correct listing card fields before publish

Before publish, a **Broker** may correct a **Listing**'s card fields—price, NOI, cap rate, size, and as-of date—while the source document text stays read-only. After publish those fields stay fixed until the **Listing** is removed; a new upload does not overwrite a published listing ([ADR 0006](0006-listings-enter-catalog-on-publish.md)).

## Considered Options

- The only fix is to delete the source and upload again.