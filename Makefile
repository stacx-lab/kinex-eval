PYTHON ?= .venv/bin/python
KINEX_EVAL = $(PYTHON) -m kinex_eval
KINEX_SIM ?= ../kinex-sim
FAMILIES = task01 task02 task03 task04 task05 task06 task07 task08
SIMULATORS = robocasa libero robotwin robotwin-plus robodojo behavior handson

.DEFAULT_GOAL := install
.PHONY: install test lint dist $(FAMILIES) $(addsuffix -assets,$(FAMILIES)) \
        $(addsuffix -clean,$(FAMILIES)) $(addprefix sim-,$(SIMULATORS)) \
        $(addprefix sim-,$(addsuffix -clean,$(SIMULATORS)))

install:
	uv venv --python 3.12
	uv pip install --python $(PYTHON) -e '.[dev,harbor]' -e '$(KINEX_SIM)[cli]'

test:
	$(PYTHON) -m pytest -q

lint:
	$(PYTHON) -m ruff check src tasks tests

dist:
	$(PYTHON) -m build

$(FAMILIES):
	$(KINEX_EVAL) prepare $@ $(ARGS)

$(addsuffix -assets,$(FAMILIES)):
	$(KINEX_EVAL) generate $(@:-assets=) --prepared .local/prepared/$(@:-assets=)/prepared.json $(ARGS)

$(addsuffix -clean,$(FAMILIES)):
	$(KINEX_EVAL) clean $(@:-clean=) $(ARGS)

# Simulator builds and cleanup are explicit, independent of task preparation.
sim-robocasa sim-robocasa-clean: FAMILY = task01
sim-libero sim-libero-clean: FAMILY = task02
sim-robotwin sim-robotwin-clean: FAMILY = task03
sim-robotwin-plus sim-robotwin-plus-clean: FAMILY = task08
sim-robodojo sim-robodojo-clean: FAMILY = task04
sim-behavior sim-behavior-clean: FAMILY = task05
sim-handson sim-handson-clean: FAMILY = task06

$(addprefix sim-,$(SIMULATORS)):
	$(KINEX_EVAL) prepare-sim $(FAMILY) $(ARGS)

$(addprefix sim-,$(addsuffix -clean,$(SIMULATORS))):
	$(KINEX_EVAL) clean-sim $(FAMILY) $(ARGS)
