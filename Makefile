PYTHON ?= python
AGENT_MEMORY_PATH ?= output/agent_memory.json
export AGENT_MEMORY_PATH

.PHONY: install run rag-all extract poisoned agent agent-eval api

install:
	$(PYTHON) -m pip install -r requirements.txt

# RAG pipeline (exact former `make run` recipe). Block-1 extraction stays `make extract`.
rag-all:
	$(PYTHON) main.py rag-all

# Agent. One-shot: make run ASK="your question"; omit ASK for the interactive REPL.
run:
	$(PYTHON) main.py agent $(if $(ASK),--ask "$(ASK)")

api:
	$(PYTHON) main.py api

extract:
	$(PYTHON) main.py run --config configs/api_t0.yaml --golden --prompt latest --golden-version latest

# Same agent entry as `run` (kept for older notes that say `make agent`).
agent:
	$(PYTHON) main.py agent $(if $(ASK),--ask "$(ASK)")

# Agent eval suite. Optional: ONLY=a01 REPEAT=1 TAG=smoke
agent-eval:
	$(PYTHON) main.py agent-eval $(if $(ONLY),--only $(ONLY)) $(if $(REPEAT),--repeat $(REPEAT)) $(if $(TAG),--tag $(TAG))

# real docs + data/poisoned fixtures -> data/poisoned/{md,chunks.jsonl} + index_hw03/
# Does not rewrite data/chunks.jsonl or index/.
poisoned:
	$(PYTHON) main.py ingest --sources data,data/poisoned --out data/poisoned
	$(PYTHON) main.py chunk --md data/poisoned/md --out data/poisoned
	$(PYTHON) main.py index --chunks data/poisoned/chunks.jsonl --index index_hw03
