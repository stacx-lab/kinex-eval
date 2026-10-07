PYTHON ?= .venv/bin/python

.PHONY: install test lint
install:
	uv venv --python 3.12
	PYTHONPATH=src $(PYTHON) -m rlebench2.vendor
	uv pip install --python $(PYTHON) -e '.[dev,harbor]' -e third_party/RoboEnv -e third_party/RoboEnv/runtime

test:
	$(PYTHON) -m pytest -q

lint:
	$(PYTHON) -m ruff check src tasks tests

# Build the heavy simulator base explicitly; task builds never rebuild it.
.PHONY: sim-robocasa sim-robocasa-clean task01 task01-assets task01-clean
sim-robocasa:
	$(PYTHON) -m rlebench2 prepare-sim task01 $(ARGS)

sim-robocasa-clean:
	$(PYTHON) -m rlebench2 clean-sim task01 $(ARGS)

task01:
	$(PYTHON) -m rlebench2 prepare task01 $(ARGS)

task01-assets:
	$(PYTHON) -m rlebench2 generate task01 --prepared .local/prepared/task01/prepared.json $(ARGS)

task01-clean:
	$(PYTHON) -m rlebench2 clean task01 $(ARGS)

.PHONY: sim-libero sim-libero-clean task02 task02-assets task02-clean
sim-libero:
	$(PYTHON) -m rlebench2 prepare-sim task02 $(ARGS)

sim-libero-clean:
	$(PYTHON) -m rlebench2 clean-sim task02 $(ARGS)

task02:
	$(PYTHON) -m rlebench2 prepare task02 $(ARGS)

task02-assets:
	$(PYTHON) -m rlebench2 generate task02 --prepared .local/prepared/task02/prepared.json $(ARGS)

task02-clean:
	$(PYTHON) -m rlebench2 clean task02 $(ARGS)

.PHONY: sim-robotwin sim-robotwin-clean task03 task03-assets task03-clean
sim-robotwin:
	$(PYTHON) -m rlebench2 prepare-sim task03 $(ARGS)

sim-robotwin-clean:
	$(PYTHON) -m rlebench2 clean-sim task03 $(ARGS)

task03:
	$(PYTHON) -m rlebench2 prepare task03 $(ARGS)

task03-assets:
	$(PYTHON) -m rlebench2 generate task03 --prepared .local/prepared/task03/prepared.json $(ARGS)

task03-clean:
	$(PYTHON) -m rlebench2 clean task03 $(ARGS)

.PHONY: sim-robodojo sim-robodojo-clean task04 task04-assets task04-clean
sim-robodojo:
	$(PYTHON) -m rlebench2 prepare-sim task04 $(ARGS)

sim-robodojo-clean:
	$(PYTHON) -m rlebench2 clean-sim task04 $(ARGS)

task04:
	$(PYTHON) -m rlebench2 prepare task04 $(ARGS)

task04-assets:
	$(PYTHON) -m rlebench2 generate task04 --prepared .local/prepared/task04/prepared.json $(ARGS)

task04-clean:
	$(PYTHON) -m rlebench2 clean task04 $(ARGS)

.PHONY: sim-behavior sim-behavior-clean task05 task05-assets task05-clean
sim-behavior:
	$(PYTHON) -m rlebench2 prepare-sim task05 $(ARGS)

sim-behavior-clean:
	$(PYTHON) -m rlebench2 clean-sim task05 $(ARGS)

task05:
	$(PYTHON) -m rlebench2 prepare task05 $(ARGS)

task05-assets:
	$(PYTHON) -m rlebench2 generate task05 --prepared .local/prepared/task05/prepared.json $(ARGS)

task05-clean:
	$(PYTHON) -m rlebench2 clean task05 $(ARGS)
