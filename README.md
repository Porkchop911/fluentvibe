# FluentVibe

[![tests](https://github.com/Porkchop911/fluentvibe/actions/workflows/tests.yml/badge.svg)](https://github.com/Porkchop911/fluentvibe/actions/workflows/tests.yml)

Write protocols for Tecan FluentControl in Python, check them in a simulator before they reach the instrument, and compile them to `.xscr` scripts that FluentControl can open. Existing scripts can be read back into Python, and a local language model can draft protocols that go through the same checks.

![Replay of a magnetic bead cleanup: the deck and every well after each step](docs/img/replay.gif)

*`fluentvibe replay` on the [bead cleanup example](examples/bead_cleanup_offline.py): the deck and every well after each step.*

## Try it without FluentControl

```bash
git clone https://github.com/Porkchop911/fluentvibe.git && cd fluentvibe
python -m pip install -e .
python examples/bead_cleanup_offline.py
fluentvibe replay examples/bead_cleanup_offline.py -o cleanup.html
```

This needs Python 3.11 or newer. The last command writes the page shown above.

## A protocol in Python

```python
from fluentvibe import Worktable, Reagent, Plate96, MCA100Box

input_dna = Reagent("Input gDNA")

wt = Worktable(name="Simple transfer", comment="Move liquid from one plate to another")

wt.group("Setup")
src = wt.place(Plate96("SourcePlate", catalog="96 Well Flat"), "Nest", 1)
dst = wt.place(Plate96("DestPlate", catalog="96 Well Flat"), "Nest", 2)
tips = wt.place(MCA100Box("Tips", catalog="MCA96, 100ul, Box"), "Nest", 4)

src.fill_all(input_dna, 50.0)

wt.group("Transfer")
head = wt.mca96
head.mount_adapter()
head.pick_up(tips)
head.aspirate(src, 20.0, liquid_class="Water Free Single")
head.dispense(dst, 20.0, liquid_class="Water Free Single")
head.return_tips(tips)
head.drop_adapter()

wt.simulate()
print(wt.snapshots[-1].labware("DestPlate").well("A1").layers)
```

If a step could not work, `fluentvibe check` names the line that caused it:

```text
my_protocol.py:16: [error] Aspirate: well 'A1' on 'Source' short by 15.00 uL
    hint: The source well does not contain enough liquid for the requested
    aspirate. Increase the initial fill volume on the source labware ...
```

## What it does

```text
Python  ->  protocol steps  ->  simulator  ->  .xscr script for FluentControl
   ^                                                    |
   +--------------------  decompiler  <-----------------+
```

| Part | What you get |
|---|---|
| Authoring API | Worktables, labware, reagents, MCA96 and LiHa heads, gripper, loops and conditions. Volumes can be FluentControl variables and formulas |
| Simulator | The contents of every well after every step. Stops on missing tips or adapters, occupied positions, overdraws and too little liquid |
| Compiler and decompiler | Python to `.xscr`. Back the other way, the deck, variables and partial-plate pipetting become readable Python; commands that have no Python form yet, such as full-plate pipetting, tip pick-up, gripper moves and loops, are kept as the original FluentControl blocks, so the script still compiles back unchanged |
| Drafting with a local model | Attach a protocol as PDF or text. The model writes the Python, open questions come back to you, and the draft has to pass the simulator and your instructions |
| Opentrons import | Converts Opentrons protocols without a model. 141 of 149 library protocols that fit the test deck passed every check |
| Web app and VS Code extension | Deck setup, protocol library, drafting and replay in the browser; diagnostics, quick fixes and inline edits in the [editor](editors/vscode/README.md) |

## Status

FluentVibe is an active preview, public since May 2026. More than 1,000 automated tests run on Windows for every change.

- **This repository has no record of a run on a physical instrument.** The last documented FluentControl check, in June 2026, opened 19 generated protocols in the simulated instrument: 2 passed its own check without errors, the rest failed in [a few systematic classes](docs/skill-authoring/fc-validation-findings.md). Hand-written protocols are not covered by that number.
- Simulation checks the modelled liquid and deck. It says nothing about chemistry, collisions or whether the instrument is ready. Review and validate every script in FluentControl and on your own setup before running it.
- Compiling, the labware catalog and deck profiles need a licensed FluentControl installation. The checksum in a compiled script comes from a helper package that isn't public yet. Without it, `fluentvibe compile` says so, and FluentControl may refuse the script.
- Which commands are covered is listed in the [capability matrix](docs/capability-matrix.md).
- FluentVibe is not affiliated with Tecan. The source is visible for review, and no open-source license has been granted yet ([notice](NOTICE.md)).

Feedback from people who write FluentControl scripts is very welcome: does the API match how you think about a protocol, and which commands are missing? Please [open an issue](https://github.com/Porkchop911/fluentvibe/issues).

## With FluentControl

FluentVibe reads labware, workspaces, positions and liquid classes from the local installation, by default from `C:\ProgramData\Tecan\VisionX\Database`. Set `FLUENTVIBE_FC_INSTALL` to use another folder. Compiling needs a real workspace, so start from one:

```python
wt = Worktable.from_workspace("780_Empty", auto_place=False, protocol_name="Simple transfer")
# place labware and add steps as above, on that workspace's own positions ("Site" here)
wt.compile("simple_transfer.xscr")
```

```bash
fluentvibe catalog refresh                    # read the installation
fluentvibe catalog find magnet                # look up labware
fluentvibe workspace-app                      # set up a deck in the browser

fluentvibe check my_protocol.py               # errors at the line that caused them
fluentvibe compile my_protocol.py             # write the .xscr
fluentvibe decompile script.xscr -o script.py # and back

fluentvibe fc-open my_protocol.py             # load it into FluentControl and read the InfoPad
fluentvibe fc-pull my_protocol.py             # bring edits made in FluentControl back to Python
```

`SAMPLE_UL = wt.volume("SAMPLE_UL", 20)` declares a volume as a FluentControl variable, and volumes calculated from it are written as formulas. FluentControl accepts them; the values haven't been confirmed in an instrument run yet.

## Drafting with a local model

Any OpenAI-compatible server works, such as LM Studio, Ollama or vLLM:

```bash
export FLUENTVIBE_LM_ENDPOINT="http://localhost:1234/v1/chat/completions"
export FLUENTVIBE_LM_MODEL="your-model-name"

fluentvibe author "Automate this on this deck" --document protocol.pdf \
    --profile build/workspaces/<deck> --output-dir out/ --check-instructions

fluentvibe opentrons opentrons_protocol.py --profile build/workspaces/<deck> -o out/   # needs no model
```

Set `FLUENTVIBE_LM_API_KEY` if your server needs a key. The [CLI guide](docs/cli.md) covers the commands and settings, and the [demo guide](docs/demo-guide.md) walks through a full session.

## Documentation

| Topic | Read |
|---|---|
| Start here | [Repository overview](docs/repository-overview.md), [reviewer guide](docs/reviewer-guide.md), [glossary](docs/glossary.md) |
| Writing protocols | [Authoring API](docs/authoring.md), [partial MCA columns](docs/partial-mca-authoring.md), [simulator](docs/simulator.md) |
| FluentControl | [Catalog](docs/catalog.md), [compile path](docs/compile-path.md), [decompiler](docs/decompile.md), [deployment](docs/deployment.md) |
| Tools | [CLI](docs/cli.md), [web app](docs/workspace-app.md), [VS Code extension](editors/vscode/README.md) |
| Internals | [Architecture](docs/architecture.md), [development](docs/development.md), [reliability scorecard](docs/reliability-scorecard.md), [model tool evaluation](docs/strata-evaluation.md) |

The package is in `fluentvibe/`, examples in `examples/`, tests in `tests/`, and development helpers in `scripts/`. Run the tests with `python -m pip install -e ".[dev]"` and `python -m pytest tests/ -q`.
