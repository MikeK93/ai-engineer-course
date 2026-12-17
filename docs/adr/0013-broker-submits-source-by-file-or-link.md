# Brokers submit sources by file or one-time link fetch

A **Broker** may add a **Source Document** by uploading a file or submitting an HTML link; the link is fetched once and retained, with no later crawl. At most ten such submissions per **Broker** per UTC day—an eleventh creates no **Job**. Extraction adds **Listings** to that **Broker**'s private list, each linked to the source; **Catalog** entry remains publish-only ([ADR 0006](0006-listings-enter-catalog-on-publish.md)).

## Considered Options

- Documents enter only through offline ingest commands.