# Task factory. Every target that a judge needs works without a model key.
SHELL := /bin/bash
REPO ?= adapters/click.yaml
SET ?= $(shell ls -d outputs/*/ 2>/dev/null | head -1)
HARBOR ?= uv run harbor
FACTORY := uv run factory --repo $(REPO)

.PHONY: setup doctor test selfcheck selfcheck-gates image verify demo replay reproduce run docs diversity prepush clean

setup:            ## python env, clone of the target repo at the base commit, novelty refs
	bash scripts/setup.sh $(REPO)

doctor:           ## versions and prerequisites
	$(FACTORY) doctor

test:             ## unit tests, no Docker
	uv run pytest -m "not docker"

selfcheck:        ## every canary, including the nine cheat patches (Docker)
	$(FACTORY) selfcheck

selfcheck-gates:  ## gate canaries for G2, G9, G10, G11: real input passes, planted bad input is rejected (no Docker)
	$(FACTORY) selfcheck-gates

image:            ## build or reuse the task environment image
	$(FACTORY) image

clean:            ## remove scratch folders (runs/ and work/ are git-ignored)
	@echo "Scratch lives in work/, runs/ and outputs-replay/. Remove them by hand if you want the space back."

verify:           ## official harbor nop and oracle on every shipped task (no key)
	$(FACTORY) verify $(if $(SET),--set $(SET),)

TASKS ?=

replay:           ## rebuild shipped packages from recorded answers, byte for byte (no key)
	$(FACTORY) replay $(if $(SET),--set $(SET),) $(if $(TASKS),--only $(TASKS),)

reproduce: replay ## same as replay

demo:             ## end to end in under three minutes, no key (replayed answers, live Docker and Harbor)
	$(FACTORY) demo $(if $(SET),--set $(SET),)

docs:             ## report.json, then the number blocks of README and docs, then claims_check
	$(FACTORY) report $(if $(SET),--set $(SET),)
	$(FACTORY) docs $(if $(SET),--set $(SET),)

diversity:        ## G16: derived labels, execution footprints, banner canary (Docker)
	$(FACTORY) diversity $(if $(SET),--set $(SET),)

prepush:          ## checks before the repo goes public: secrets, file sizes, paths, tests, style
	bash scripts/prepush.sh

run:              ## live run, batch 1 (needs a key or a Claude Code login)
	$(FACTORY) run --n 5 --seed 42 --batch 1
