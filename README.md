# fluentvibe

fluentvibe brings Python authoring, simulation, and inspectable protocol output
to Tecan FluentControl. Build protocols in code, explore an existing method,
or use a local model to help draft a protocol grounded in your workspace.

The public API is built around `Worktable`, labware, reagents, and pipetting
heads. Method calls emit protocol IR steps; the simulator walks that IR to
reconstruct liquid and deck state; the compiler renders `.xscr` XML that
FluentControl can load.

```text
Python authoring code
  -> Worktable / Labware / Reagent / Head methods
  -> Protocol IR
  -> Simulator snapshots and physical invariant checks
  -> .xscr XML for FluentControl
```

## Project Status

This is an active development preview with working authoring, simulation,
compilation, and inspection workflows. We welcome technical feedback from the
lab automation community, especially on real workflow fit and command coverage.
Production use requires further qualification.

- Source is visible for review, but no open-source license has been granted
  yet. See [NOTICE.md](NOTICE.md).
- Some features require a locally licensed FluentControl installation.
- Generated `.xscr` files must be reviewed and validated before instrument use.
- The bundled Tecan/FluentControl-facing reference data is under active
  provenance review; see [REVIEW_NOTES.md](REVIEW_NOTES.md).

## What Works Today

- Python authoring API for worktables, labware, reagents, MCA96/LiHa-style
  liquid handling, grouping, loops, and conditionals.
- Simulator with per-step snapshots and physical checks such as occupied
  slots, missing tips/adapters, overdraws, and insufficient volume.
- `.xscr` compiler for authored protocols.
- `.xscr` decompiler for recovering a fluentvibe-style Python representation
  from supported FluentControl XML.
- Catalog indexing against a local FluentControl install for labware,
  workspaces, sites, and liquid classes.
- CLI entry points for compile, simulate, decompile, catalog, and prompt
  authoring flows.
- A local workspace setup web app (`fluentvibe workspace-app`) for choosing a
  workspace, laying out labware, saving a profile, and driving the authoring,
  simulate/compile, decompile, catalog, and deploy flows from one browser tab.
- Reusable protocol blocks and runtime volume expressions for composing
  transfers and bead-cleanup workflows.
- Partial MCA column transfers with explicit source/destination mapping and
  simulator checks; see [partial MCA authoring](docs/partial-mca-authoring.md).
- VS Code integration for diagnostics, protocol discussion, and assisted edits;
  see the [extension guide](editors/vscode/README.md).

Simulation checks the modeled liquid and deck state. It does not establish
chemical validity, collision-free motion, or instrument readiness. Local-model
drafts remain reviewable suggestions; FluentControl acceptance and site-specific
method validation are separate steps.

## Help Shape the Next Release

The most useful feedback is on the domain model and workflow fit:

- Does the API match how FluentControl users think about protocols?
- Are worktables, labware, reagents, tips, and heads modeled at the right
  level?
- Which FluentControl commands or workflow patterns are missing?
- Are simulator checks catching useful mistakes?
- Would decompile-to-Python help with reviewing or modernizing existing
  methods?

## Quickstart

```bash
python -m pip install -e ".[dev]"
python -m pytest tests/ -q
```

Minimal authoring example:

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

This runs without FluentControl, using default labware geometry. Compiling to
`.xscr` needs a real workspace from an indexed FluentControl install, so build
the worktable from it and place labware on that workspace's own locations:

```python
wt = Worktable.from_workspace("780_Empty", auto_place=False, protocol_name="Simple transfer")
# place labware and add steps as above, using that workspace's locations ("Site" here)
wt.compile("simple_transfer.xscr")
```

`python examples/simple_transfer.py` does both: it always simulates, and it
compiles when a catalog index is available. The other examples that call
`from_workspace` need a FluentControl install.

## FluentControl Dependency

fluentvibe can run some authoring and simulator paths without FluentControl, but
install-backed catalog and workspace features need a local FluentControl
database. By default the catalog indexer looks for:

```text
C:\ProgramData\Tecan\VisionX\Database
```

Override this with `FLUENTVIBE_FC_INSTALL` or the relevant CLI flag. If no install
is reachable, tests marked `deck` run against a small synthetic catalog
(`tests/conftest.py`), and tests of the real index skip.

## CLI

```bash
fluentvibe compile examples/simple_transfer.py
fluentvibe simulate examples/simple_transfer.py
fluentvibe check examples/simple_transfer.py
fluentvibe decompile path/to/protocol.xscr -o protocol.py
fluentvibe catalog info
fluentvibe catalog find magnet
fluentvibe catalog refresh
```

`fluentvibe check <protocol.py>` analyzes a protocol and prints diagnostics —
Python build errors and simulator failures — positioned at the authoring line
that caused them, each with a repair hint and, where mechanical, a suggested
fix. Add `--json` for machine-readable output, or `--explain` for a
plain-language LLM explanation per diagnostic (needs a reachable LM endpoint;
see `FLUENTVIBE_LM_ENDPOINT`). `fluentvibe edit <protocol.py> --start L --end L -m "..."` rewrites a line range
from a plain-language instruction (LLM) and re-validates the result, and
`fluentvibe complete <protocol.py> --line L --col C` lists catalog/API
completions. These are the headless core of the editor copilot (see
[docs/copilot-design.md](docs/copilot-design.md)); the VS Code extension under
[editors/vscode/](editors/vscode/) wraps them (diagnostics, quick-fixes,
autocomplete, Ctrl+I inline edit). Example:

```text
my_protocol.py:16: [error] Aspirate: well 'A1' on 'Source' short by 15.00 uL
    hint: The source well does not contain enough liquid for the requested
    aspirate. Increase the initial fill volume on the source labware ...
```

### Prompt authoring

The `author` and `chat` flows talk to any OpenAI-compatible chat endpoint
(LM Studio, Ollama, vLLM, …). Point them at your local server with environment
variables or per-command flags:

```bash
export FLUENTVIBE_LM_ENDPOINT="http://localhost:1234/v1/chat/completions"
export FLUENTVIBE_LM_MODEL="your-model-name"
# If the endpoint requires bearer authentication, set FLUENTVIBE_LM_API_KEY in your shell.
# Qwen-compatible servers: optionally cap reasoning effort for faster exploratory runs.
# Omit this to preserve the server default; valid values: low, medium, high, xhigh.
# export FLUENTVIBE_LM_REASONING_EFFORT=medium
fluentvibe author "Transfer 20 uL from a source to a dest 96-well plate"

# or override per run:
fluentvibe author "..." --endpoint http://localhost:1234/v1/chat/completions --model your-model-name
```

### Documents, instructions, FluentControl

```bash
# Document -> Bench Spec -> protocol from checked building blocks (CLI only; the
# Fast mode was removed from the web app and VS Code on 2026-10-06);
# open values become questions; the request's instructions and the document's
# steps are checked on the result; optional FluentControl InfoPad check.
fluentvibe author-spec protocol.pdf --profile build/workspaces/<deck> -o out/ \
    --request "20 ul samples, whole plate, ethanol via the FCA" --check-instructions --fc-check

# The model writes the DSL itself (full path), with the same checklist.
fluentvibe author "Automate this on this deck" --document protocol.pdf \
    --profile build/workspaces/<deck> --output-dir out/ --check-instructions

fluentvibe opentrons opentrons_protocol.py --profile build/workspaces/<deck> -o out/   # no model
fluentvibe requirements my_protocol.py --request "..." --document protocol.pdf       # checklist beside the file
fluentvibe replay my_protocol.py        # HTML: the deck and every well after each step
fluentvibe fc-open my_protocol.py       # load into FluentControl, read the InfoPad
fluentvibe fc-pull my_protocol.py       # map FluentControl edits back to Python variables
```

`SAMPLE_UL = wt.volume("SAMPLE_UL", 20)` declares a volume as a FluentControl
variable; `wt.volume("REMOVE_UL", SAMPLE_UL + BEADS_UL - 5)` also emits a Set
Variable step with that calculation, and steps given these values reference the
variables, so an edit in FluentControl carries through at run time.

`wt.add(reagent, to=plate, volume_ul=...)` adds a reagent with the source
trough, head, tips and fill resolved from the deck profile; `head=`,
`liquid_class_var=`, `columns=` are enforced or refused
([docs/adr-authoring-resolver.md](docs/adr-authoring-resolver.md)).
A demo walk-through is in [docs/demo-guide.md](docs/demo-guide.md).

## Documentation

- [Repository overview](docs/repository-overview.md)
- [Capability matrix](docs/capability-matrix.md)
- [Reliability scorecard](docs/reliability-scorecard.md)
- [Reviewer guide](docs/reviewer-guide.md)
- [Architecture](docs/architecture.md)
- [Authoring API](docs/authoring.md)
- [Workspace app](docs/workspace-app.md)
- [VS Code extension](editors/vscode/README.md)
- [Partial MCA authoring](docs/partial-mca-authoring.md)
- [Local model tool evaluation](docs/strata-evaluation.md)
- [Catalog system](docs/catalog.md)
- [Simulator](docs/simulator.md)
- [Compile path](docs/compile-path.md)
- [Deployment](docs/deployment.md)
- [CLI](docs/cli.md)
- [Decompiler](docs/decompile.md)
- [Development](docs/development.md)
- [Glossary](docs/glossary.md)

## Repository Layout

```text
docs/       Documentation for reviewers and developers
examples/   Example authored protocols
fluentvibe/   Python package
tests/      Unit, integration, and regression tests
scripts/    Local development and validation helpers
```

## License

No license has been granted yet. The code is source-visible for review only.
See [NOTICE.md](NOTICE.md).
