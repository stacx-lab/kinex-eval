PYTHON ?= .venv/bin/python
RLEBENCH = $(PYTHON) -m rlebench2
ROSBRIDGE ?= ../rosbridge
FAMILIES = task01 task02 task03
SIMULATORS = robotwin robotwin-plus

.DEFAULT_GOAL := install
.PHONY: install test lint dist $(FAMILIES) $(addsuffix -assets,$(FAMILIES)) \
        $(addsuffix -clean,$(FAMILIES)) $(addprefix sim-,$(SIMULATORS)) \
        $(addprefix sim-,$(addsuffix -clean,$(SIMULATORS)))

install:
	uv venv --python 3.12
	uv pip install --python $(PYTHON) -e '.[dev,harbor]' -e $(ROSBRIDGE)

test:
	$(PYTHON) -m pytest -q

lint:
	$(PYTHON) -m ruff check src tasks tests

dist:
	$(PYTHON) -m build

$(FAMILIES):
	$(RLEBENCH) prepare $@ $(ARGS)

$(addsuffix -assets,$(FAMILIES)):
	$(RLEBENCH) generate $(@:-assets=) --prepared .local/prepared/$(@:-assets=)-rosbridge/prepared.json $(ARGS)

$(addsuffix -clean,$(FAMILIES)):
	$(RLEBENCH) clean $(@:-clean=) --variant rosbridge $(ARGS)

# Simulator builds and cleanup are explicit, independent of task preparation.
# task01 and task02 share the RoboTwin simulator base.
sim-robotwin sim-robotwin-clean: FAMILY = task01
sim-robotwin-plus sim-robotwin-plus-clean: FAMILY = task03

$(addprefix sim-,$(SIMULATORS)):
	$(RLEBENCH) prepare-sim $(FAMILY) $(ARGS)

$(addprefix sim-,$(addsuffix -clean,$(SIMULATORS))):
	$(RLEBENCH) clean-sim $(FAMILY) $(ARGS)
