# CLI

`fluentvibe/cli.py`

The `fluentvibe` command is the front end of the package. `fluentvibe --help`
lists every command, and `fluentvibe <command> --help` its options. The main ones:

| Command | What it does |
|---|---|
| `compile`, `decompile`, `deploy` | Python to `.xscr`, back to Python, and into the FluentControl datastore |
| `simulate`, `check`, `replay` | Run the simulator, list errors at their source line, write an HTML replay |
| `fc-open`, `fc-pull` | Open a protocol in FluentControl and read the InfoPad; bring edits made there back |
| `edit`, `complete`, `lsp` | Editor helpers: change lines from an instruction, completions, language server |
| `author`, `chat`, `author-spec`, `requirements` | Draft with a local model and check a draft against instructions |
| `opentrons`, `protocols` | Convert Opentrons protocols, search the protocol collections |
| `catalog refresh`, `catalog info`, `catalog find` | Index and search the local FluentControl installation |
| `workspace-app` | The local web app |

The `fluentvibe` script is registered via `pyproject.toml`'s
`[project.scripts]` block; running `pip install -e .` from the repo root
makes the command available.

## `compile`

```
fluentvibe compile examples/simple_transfer.py
fluentvibe compile examples/simple_transfer.py -o /tmp/out.xscr
```

Loads the input `.py` file, calls its `build_worktable()` factory (or uses
a top-level `wt: Worktable` if no factory exists), renders the IR via
`Worktable.compile()`, and writes the `.xscr` to the given path (default:
input filename with the `.xscr` suffix).

The protocol script must therefore expose either:

```python
def build_worktable() -> Worktable: ...
```

or

```python
wt = ...      # built at module level
```

The CLI loader is in `cli.py:_load_protocol` (`cli.py:101`).

## `simulate`

```
fluentvibe simulate examples/simple_transfer.py
fluentvibe simulate examples/simple_transfer.py --json
fluentvibe simulate decompiled_protocol.py --strict --fail-on-opaque --coverage
```

Loads the protocol the same way as `compile`, but instead of rendering it
runs `wt.simulate()` and prints a per-step summary.

For decompiled or production-style validation, prefer
`simulate --strict --fail-on-opaque`. `--strict` requires a bound
workspace plus strict slot/catalog semantics. `--fail-on-opaque` upgrades
unmodeled runtime or raw commands from a soft `passed_with_opaque` report
to an exit-1 validation failure.

Default output (text mode):

```
  step   0 AddLabwareStep            labware= 1  tips=  0  tip_vol=0.0 µL
  step   1 AddLabwareStep            labware= 2  tips=  0  tip_vol=0.0 µL
  step   2 AddLabwareStep            labware= 3  tips=  0  tip_vol=0.0 µL
  step   3 GetHeadAdapterStep        labware= 3  tips=  0  tip_vol=0.0 µL
  step   4 PickUpTipsStep            labware= 3  tips= 96  tip_vol=0.0 µL
  step   5 AspirateStep              labware= 3  tips= 96  tip_vol=1920.0 µL
  step   6 DispenseStep              labware= 3  tips= 96  tip_vol=0.0 µL
  step   7 SetTipsBackStep           labware= 3  tips=  0  tip_vol=0.0 µL
  step   8 DropHeadAdapterStep       labware= 3  tips=  0  tip_vol=0.0 µL
```

With `--json`, each snapshot is emitted as a JSON record:

```json
{
  "step_index": 5,
  "step_type": "AspirateStep",
  "labware": ["SourcePlate", "DestPlate", "Tips"],
  "mca_adapter": "EVA[001]",
  "mca_tip_box": "Tips",
  "mca_tip_volume_total_ul": 1920.0
}
```

Useful for piping into `jq` or feeding a downstream tool.

The JSON payload includes the structured simulator report:

- `status`: `passed`, `passed_with_opaque`, or `failed`
- `failure`: `null` on success, otherwise `{category, exception_type, message, ...}`

When `simulate` exits nonzero and a report exists, JSON mode still prints
the report to stdout and returns exit code 1. Text mode prints the failure
category in stderr, for example `Simulation failed [workspace_binding]`.

## `check`, `edit`, `complete`

```
fluentvibe check my_protocol.py [--json] [--explain]
fluentvibe edit my_protocol.py --start L --end L -m "..."
fluentvibe complete my_protocol.py --line L --col C
```

`check` prints diagnostics, both Python build errors and simulator failures, at
the authoring line that caused them, each with a repair hint and, where
mechanical, a suggested fix. `--json` gives machine-readable output, `--explain`
adds a plain-language explanation per diagnostic (needs a model endpoint).

```text
my_protocol.py:16: [error] Aspirate: well 'A1' on 'Source' short by 15.00 uL
    hint: The source well does not contain enough liquid for the requested
    aspirate. Increase the initial fill volume on the source labware ...
```

`edit` rewrites a line range from an instruction (model) and validates the
result. `complete` lists catalog and API completions. These are the headless core
of the [VS Code extension](../editors/vscode/README.md); see
[copilot-design.md](copilot-design.md).

## `replay`

```
fluentvibe replay my_protocol.py [-o OUT.html] [--profile DIR]
```

Writes one HTML page without external files: the deck and every well after each
protocol step, with a slider and a play button.

## `decompile`

```
fluentvibe decompile examples/simple_transfer.xscr
fluentvibe decompile some_lab.xscr -o some_lab.py
fluentvibe decompile some_lab.xscr --strict
```

Inverse of `compile`. Parses the `.xscr` into the Pydantic `Protocol`
IR, then emits a self-contained fluentvibe Python module with a
`build_worktable()` factory. Default output path is the input with
`.py` extension.

Output:

```
Decompiled examples/simple_transfer.xscr -> examples/simple_transfer.py
  groups: 2, steps: 9
```

If any step decoded as `GenericStep` (a type the parser doesn't yet
understand), the count is reported. With `--strict`, presence of any
unrecognised step is an error (exit 1). Without `--strict`, the
decompiler emits a `# [decompiler] unsupported step: <name>` comment
in place and continues.

The decompiled `.py` injects a stand-in `default_reagent` and fills
every Plate/Trough so simulation runs cleanly out of the box. Replace
with real `Reagent(...)` instances to model identity (e.g. beads with
`pinned_when_magnetized=True`). See [decompile.md](decompile.md) for
the full per-step emit table and round-trip parity guarantees.

## `catalog refresh`

```
fluentvibe catalog refresh
fluentvibe catalog refresh --install C:\Custom\Tecan\Database
fluentvibe catalog refresh --db /tmp/alt-index.db
```

Drops and rebuilds the SQL catalog index. By default reads from
`C:\ProgramData\Tecan\VisionX\Database` (override with `--install` or the
`FLUENTVIBE_FC_INSTALL` env var) and writes to
`fluentvibe/catalog/install_index.db` (override with `--db`).

Output:

```
Catalog index rebuilt:
  components     629
  workspaces     104
  sites          571
  fixed_deck     354
  tip_box        95
  tube_rack      63
  plate          50
  trough         25
  hotel          11
  waste_chute    11
  wash_station   8
  adapter        6
  magnet_rack    6
```

Run this after FluentControl updates that ship new components, or after
adding custom labware to your install.

## `catalog info`

```
fluentvibe catalog info
```

```
Install path : C:\ProgramData\Tecan\VisionX\Database
Built at     : 2026-04-27T00:10:15
Fingerprint  : aa6c5febd25e10576c5b211772f7eb19f7922655d856b752c0c58b1b63dc85c8
Component categories:
  fixed_deck     354
  tip_box        95
  ...
```

Quick sanity check: did the index build, when, against which install,
what's its content distribution.

If the index is empty:

```
Catalog index is empty. Run `fluentvibe catalog refresh`.
```

(exit code 1)

## `catalog find`

```
fluentvibe catalog find magnet
fluentvibe catalog find "96 Well" --category plate
```

Substring search (case-insensitive `LIKE %pattern%`) over component names.
Optional `--category` filters by inferred category.

Output:

```
  [magnet_rack  ] 2 Landscape 7mm Nest Magnet Teleshake Segment
  [magnet_rack  ] 24 Magnet Plate
  [magnet_rack  ] Landscape Nest Magnet Teleshake Segment

3 match(es).
```

Exit 0 on hits, exit 1 on no matches.

## `chat` / `author` (LM authoring)

```
fluentvibe chat --output-dir build/run [--model-trace] [--lab-scope skills|enforce|cheatsheet|off] [--retry-budget N]
```

`--lab-scope` (env `FLUENTVIBE_LAB_SCOPE`) selects the narrowed-scope
grounding layer: `skills` (**default** — assemble context from the relevant
granular skill files and restrict tools to the curated whitelist),
`enforce` (inject the monolithic cheatsheet + the same whitelist/tool
restriction), `cheatsheet` (inject the cheatsheet only), `off`
(byte-identical to the pre-experiment baseline).

**To reproduce the baseline, pass `--lab-scope off`** (or
`FLUENTVIBE_LAB_SCOPE=off`). The repair loop has a structural ~8-iteration
floor; pair a scoped run with `--retry-budget 2` so a clean compile
terminates instead of grinding to the floor.

### From a document

```bash
# The model writes the Python itself; open values become questions.
fluentvibe author "Automate this on this deck" --document protocol.pdf \
    --profile build/workspaces/<deck> --output-dir out/ --check-instructions

# Document -> Bench Spec -> protocol from checked building blocks (CLI only).
fluentvibe author-spec protocol.pdf --profile build/workspaces/<deck> -o out/ \
    --request "20 ul samples, whole plate, ethanol via the FCA" --check-instructions --fc-check

# The request's instructions and the document's steps as a checklist beside the file.
fluentvibe requirements my_protocol.py --request "..." --document protocol.pdf
```

In a protocol, `wt.add(reagent, to=plate, volume_ul=...)` adds a reagent with the
source trough, head, tips and fill taken from the deck profile. `head=`,
`liquid_class_var=` and `columns=` are enforced or refused; see
[adr-authoring-resolver.md](adr-authoring-resolver.md).

## `opentrons`

```
fluentvibe opentrons opentrons_protocol.py --profile build/workspaces/<deck> -o out/
```

Converts an Opentrons protocol for this deck without a model, well by well, and
checks the result against the Opentrons run.

## `fc-open`, `fc-pull`

```
fluentvibe fc-open my_protocol.py [--profile DIR]
fluentvibe fc-pull my_protocol.py [--profile DIR]
```

`fc-open` compiles, opens the script in FluentControl and reads the InfoPad.
`fc-pull` lists what was changed in FluentControl since then, with the Python
lines to change. See [deployment.md](deployment.md).

## `workspace-app` (local setup & authoring web UI)

```
fluentvibe workspace-app [--host 127.0.0.1] [--port 8765]
```

Starts a local web app (stdlib HTTP server) that bundles the setup, authoring,
simulate/compile, decompile, catalog, and FluentControl-deploy flows behind one
browser tab. Defaults to loopback `127.0.0.1:8765`; `Ctrl+C` stops it. See
[workspace-app.md](workspace-app.md) for the full tour.

## Environment variables

| Variable | Default | Purpose |
|---|---|---|
| `FLUENTVIBE_INSTRUMENT` | unset | Your Fluent, as `TECAN,FLUENT,<serial>`. Without it or a saved profile, compiled device ids carry a placeholder serial. |
| `FLUENTVIBE_FC_INSTALL` | `C:\ProgramData\Tecan\VisionX\Database` | Where the catalog indexer reads from. |
| `FLUENTVIBE_LM_ENDPOINT` | `http://127.0.0.1:8080/v1/chat/completions` | Chat completions URL of an OpenAI-compatible server (LM Studio, Ollama, vLLM, ...). `--endpoint` overrides it. |
| `FLUENTVIBE_LM_MODEL` | `strata` | Model name on that server. `--model` overrides it. |
| `FLUENTVIBE_LM_API_KEY` | unset | Sent as a bearer token when the server needs one. |
| `FLUENTVIBE_LM_REASONING_EFFORT` | server default | `low`, `medium`, `high` or `xhigh`, for servers that support it. |
| `FLUENTVIBE_PROTOCOL_ROOTS` | two folders in your home folder | Folders with Opentrons and PyLabRobot protocols, separated by `;`. |
| `FLUENTVIBE_LAB_SCOPE` | `skills` | Narrowed-scope mode (`skills`/`enforce`/`cheatsheet`/`off`); `--lab-scope` overrides it. |

## Running without `pip install`

You can run the CLI directly without installing:

```
PYTHONPATH=. python -m fluentvibe.cli catalog info
PYTHONPATH=. python -m fluentvibe.cli compile examples/simple_transfer.py
```

This is the pattern the test scripts use.
