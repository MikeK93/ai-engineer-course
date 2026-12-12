# P7.18 cache key — PENDING

NOT RUN YET. No cache hit, no `make poisoned`, no miss. Do not read this file as a successful reindex.

Still required, in order:

1. Stateless `POST /ask`.
2. The same ask again, and confirm a cache hit (the request log does not grow).
3. `make poisoned`.
4. Restart the API. The index stamp is read once at startup.
5. The same ask again, and confirm a miss (a new log line).

`cache_key` in `src/agent/adapters/response_cache.py` takes the question, model, prompt version, autonomy, tool fingerprint, and index version. That is the code. It is not this experiment.
