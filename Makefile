PYTHON ?= .venv/bin/python
RLEBENCH = $(PYTHON) -m rlebench2
FAMILIES = task01 task02 task03 task04 task05 task06 task08 task09 task10 task11 task12
SIMULATORS = robocasa libero robotwin robodojo behavior simple native-libero native-robotwin native-robodojo isaaclab robotwin-plus

.DEFAULT_GOAL := install
.PHONY: install test lint dist $(FAMILIES) $(addsuffix -assets,$(FAMILIES)) \
        $(addsuffix -clean,$(FAMILIES)) $(addprefix sim-,$(SIMULATORS)) \
        $(addprefix sim-,$(addsuffix -clean,$(SIMULATORS)))

install:
	uv venv --python 3.12
	PYTHONPATH=src $(PYTHON) -m rlebench2.vendor
	uv pip install --python $(PYTHON) -e '.[dev,harbor]' -e third_party/RoboEnv -e third_party/RoboEnv/runtime -e third_party/robobridge -e third_party/robobridge/runtime

test:
	$(PYTHON) -m pytest -q

lint:
	$(PYTHON) -m ruff check src tasks tests

dist:
	$(PYTHON) -m build

$(FAMILIES):
	$(RLEBENCH) prepare $@ $(ARGS)

$(addsuffix -assets,$(FAMILIES)):
	$(RLEBENCH) generate $(@:-assets=) --prepared .local/prepared/$(@:-assets=)/prepared.json $(ARGS)

$(addsuffix -clean,$(FAMILIES)):
	$(RLEBENCH) clean $(@:-clean=) $(ARGS)

# Simulator builds and cleanup are explicit, independent of task preparation.
sim-robocasa sim-robocasa-clean: FAMILY = task01
sim-libero sim-libero-clean: FAMILY = task02
sim-robotwin sim-robotwin-clean: FAMILY = task03
sim-robotwin-plus sim-robotwin-plus-clean: FAMILY = task12
sim-robodojo sim-robodojo-clean: FAMILY = task04
sim-behavior sim-behavior-clean: FAMILY = task05
sim-simple sim-simple-clean: FAMILY = task06
sim-isaaclab sim-isaaclab-clean: FAMILY = task11

sim-native-libero sim-native-libero-clean: FAMILY = task08
sim-native-robotwin sim-native-robotwin-clean: FAMILY = task09
sim-native-robodojo sim-native-robodojo-clean: FAMILY = task10

$(addprefix sim-,$(SIMULATORS)):
	$(RLEBENCH) prepare-sim $(FAMILY) $(ARGS)

$(addprefix sim-,$(addsuffix -clean,$(SIMULATORS))):
	$(RLEBENCH) clean-sim $(FAMILY) $(ARGS)
