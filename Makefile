PYTHON ?= python
AGENT_MEMORY_PATH ?= output/agent_memory.json
export AGENT_MEMORY_PATH

.PHONY: install run extract poisoned agent

install:
	$(PYTHON) -m pip install -r requirements.txt

# RAG one-command run. The block-1 extraction recipe is `make extract`.
run:
	$(PYTHON) main.py rag-all

extract:
	$(PYTHON) main.py run --config configs/api_t0.yaml --golden --prompt latest --golden-version latest

# interactive agent (REPL). One-shot: make agent ASK="your question"
agent:
	$(PYTHON) main.py agent $(if $(ASK),--ask "$(ASK)")

# real docs + data/poisoned fixtures -> data/poisoned/{md,chunks.jsonl} + index_hw03/
# Does not rewrite data/chunks.jsonl or index/.
poisoned:
	$(PYTHON) main.py ingest --sources data,data/poisoned --out data/poisoned
	$(PYTHON) main.py chunk --md data/poisoned/md --out data/poisoned
	$(PYTHON) main.py index --chunks data/poisoned/chunks.jsonl --index index_hw03
