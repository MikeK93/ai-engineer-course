ifeq ($(OS),Windows_NT)
PYTHON ?= .venv/Scripts/python.exe
else
PYTHON ?= .venv/bin/python
endif
AGENT_MEMORY_PATH ?= output/agent_memory.json
export AGENT_MEMORY_PATH

.PHONY: install run rag-all extract poisoned agent agent-eval catalog-eval api ui

install:
	$(PYTHON) -m pip install -r requirements.txt

# RAG pipeline (exact former `make run` recipe). Block-1 extraction stays `make extract`.
rag-all:
	$(PYTHON) main.py rag-all

# Agent. One-shot: make run ASK="your question"; omit ASK for the interactive REPL.
run:
	$(PYTHON) main.py agent $(if $(ASK),--ask "$(ASK)")

# HTTP gateway. Foreground; Ctrl+C stops it. Redis must already be running.
# Defaults apply only when that variable is unset in the environment. main.py
# still loads .env, so OPENROUTER_API_KEY and AGENT_MODEL come from there.
# These exported defaults win over the same names in .env. Leave MCP_URL unset
# unless a shared corpus server is already up. SESSION_DB defaults to
# output/sessions.sqlite when unset.
REDIS_URL ?= redis://127.0.0.1:6379/0
API_RATE_LIMIT ?= 60
API_RATE_WINDOW_SECONDS ?= 60
API_KEY_BUDGET_USD ?= 10
RESPONSE_CACHE_TTL_SECONDS ?= 86400
JOB_RECORD_TTL_SECONDS ?= 604800
MCP_URL = http://127.0.0.1:8080/mcp
export REDIS_URL
export API_RATE_LIMIT
export API_RATE_WINDOW_SECONDS
export API_KEY_BUDGET_USD
export RESPONSE_CACHE_TTL_SECONDS
export JOB_RECORD_TTL_SECONDS
export MCP_URL

api:
	$(PYTHON) main.py api

job-worker:
	$(PYTHON) main.py job-worker

extract:
	$(PYTHON) main.py run --config configs/api_t0.yaml --golden --prompt latest --golden-version latest

# Same agent entry as `run` (kept for older notes that say `make agent`).
agent:
	$(PYTHON) main.py agent $(if $(ASK),--ask "$(ASK)")

# Agent eval suite. Optional: ONLY=a01 REPEAT=1 TAG=smoke
agent-eval:
	$(PYTHON) main.py agent-eval --min-pass 0.50 $(if $(ONLY),--only $(ONLY)) $(if $(REPEAT),--repeat $(REPEAT)) $(if $(TAG),--tag $(TAG))

# Catalog filter eval. Optional: TAG=smoke. A key adds the model row.
catalog-eval:
	$(PYTHON) main.py catalog-eval $(if $(TAG),--tag $(TAG))

# real docs + data/poisoned fixtures -> data/poisoned/{md,chunks.jsonl} + index_hw03/
# Does not rewrite data/chunks.jsonl or index/.
poisoned:
	$(PYTHON) main.py ingest --sources data,data/poisoned --out data/poisoned
	$(PYTHON) main.py chunk --md data/poisoned/md --out data/poisoned
	$(PYTHON) main.py index --chunks data/poisoned/chunks.jsonl --index index_hw03

# MCP server.
mcp:
	$(PYTHON) main.py mcp-server --http --host 127.0.0.1 --port 8080

# Website only. Vite dev server on port 5173. Expects the API already on 8000.
ui:
	npm run dev --prefix web -- --port 5173
