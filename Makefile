# Task factory. Every target that a judge needs works without a model key.
SHELL := /bin/bash
REPO ?= adapters/click.yaml
SET ?= $(shell ls -d outputs/*/ 2>/dev/null | head -1)
HARBOR ?= uv run harbor
FACTORY := uv run factory --repo $(REPO)

.PHONY: setup doctor test selfcheck image verify demo replay reproduce run docs prepush clean

setup:            ## python env, clone of the target repo at the base commit, novelty refs
	bash scripts/setup.sh $(REPO)

doctor:           ## versions and prerequisites
	$(FACTORY) doctor

test:             ## unit tests, no Docker
	uv run pytest -m "not docker"

selfcheck:        ## every canary, including the nine cheat patches (Docker)
	$(FACTORY) selfcheck

image:            ## build or reuse the task environment image
	$(FACTORY) image

clean:            ## remove scratch folders (runs/ and work/ are git-ignored)
	@echo "Scratch lives in work/, runs/ and outputs-replay/. Remove them by hand if you want the space back."

verify:           ## official harbor nop and oracle on every shipped task (no key)
	$(FACTORY) verify $(if $(SET),--set $(SET),)

RUNS ?= $(shell python3 -c "import json,glob; f=sorted(glob.glob('outputs/*/shipped.json')); print(','.join(sorted({r['run_id'] for r in json.load(open(f[0]))})) if f else '')")
TASKS ?=

replay:           ## rebuild shipped packages from recorded answers, byte for byte (no key)
	$(FACTORY) replay --runs $(RUNS) $(if $(TASKS),--only $(TASKS),)

run:              ## live run, batch 1 (needs a key or a Claude Code login)
	$(FACTORY) run --n 5 --seed 42 --batch 1
