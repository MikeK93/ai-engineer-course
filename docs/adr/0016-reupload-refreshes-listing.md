# Re-submitting a stored source document refreshes its listing

A **Source Document** already in the corpus is not indexed again. Submitting it again still extracts the listing schema and writes those values onto the one **Listing** for that document, including values a **Broker** or **Admin** edited and including a **Listing** already in the **Catalog**. A value the extraction does not state stays, and the **Listing** stays published or unpublished as it was.

## Considered Options

- Leave the stored **Listing** untouched when the corpus already has the document, so a hand edit survives a re-upload. That kept stale extractions on the desk.
