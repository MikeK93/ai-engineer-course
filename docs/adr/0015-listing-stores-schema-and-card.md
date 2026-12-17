# A stored listing is the schema extraction plus the broker card

A **Listing** keeps the course schema extraction and the broker card on the same row. The card (address, city, price, NOI, cap rate, size, as-of) is what the owner corrects before publish; schema fields fill that row and do not replace a card value the extraction does not state.

## Considered Options

- Store only the schema record and drop the broker card.
- Keep only the card and leave the schema extraction off the row.
