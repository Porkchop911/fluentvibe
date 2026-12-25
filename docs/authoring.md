# Authoring API

This is the surface authors interact with: `Worktable`, the labware classes,
the pipetting heads, the gripper, and `Reagent`. Each method is small and
emits exactly one IR step. State changes are reconstructed by the simulator
when you call `wt.simulate()`, not at authoring time.

## `Reagent`

`fluentvibe/reagent.py:14`

```python
@dataclass(frozen=True, eq=False)
class Reagent:
    name: str
    pinned_when_magnetized: bool = False
    metadata: dict[str, Any] = field(default_factory=dict, hash=False, compare=False)
```

- `eq=False` keeps Python identity (`is`-comparison) as the meaning of
  reagent equality. Two `Reagent("Ethanol 70%")` calls produce **different**
  reagents — keep one canonical instance and reference it everywhere.
- `pinned_when_magnetized=True` marks a reagent (paramagnetic beads, MyOne,
  AMPure) as immobile when its containing labware is magnetized.
  `Simulator._aspirate_one` skips such layers when the plate is on a magnet
  rack.

## `Worktable`

`fluentvibe/worktable.py:21`

The conductor: collects IR steps into groups, exposes the heads + gripper,
manages the slot map, and provides `compile()` / `simulate()`.

### Construction

```python
wt = Worktable(name="Simple transfer", comment="Move liquid")
```

Or, from a real FluentControl workspace:

```python
wt = Worktable.from_workspace(
    "780_Empty",
    auto_place=True,        # default — auto-instantiate occupants
    protocol_name="My run",
    comment="",
)
```

`from_workspace` is fully covered in [docs/catalog.md](catalog.md).

### Methods

| Method | What it does |
|---|---|
| `wt.group(name)` | Open a new IR group ("Setup", "Transfer", …). Subsequent emits land in this group. |
| `wt.place(labware, location, position)` | Add labware to a slot. Emits `AddLabwareStep`. Refuses occupied slots; refuses slots outside `valid_slots` if a workspace whitelist is set. Returns the labware (capture for chaining). |
| `wt.remove(labware)` | Pop labware from the worktable. Emits `RemoveLabwareStep`. |
| `wt.declare_variable(name, default)` | Declare a FluentControl protocol-level variable (rendered into the .xscr's `VariableDeclarations`). |
| `wt.set_sim_value(name, value)` | Provide a concrete sim-time value the simulator should substitute for a runtime variable in loops/conditionals/imports. |
| `with wt.loop(times=N or 'var', name=...)` | Context manager. Steps emitted inside the `with` block become a `LoopStep.steps` body. `times` is either a literal int or a runtime-variable name (resolved via `set_sim_value`). |
| `with wt.conditional(left='var', op='>=', right=7, name=...)` | Context manager. Steps emitted inside become a `ConditionalStep.then_steps` body. `op` is one of `==`/`!=`/`<`/`<=`/`>`/`>=`. else-branch authoring is not part of v1.1 — populate `cond.else_steps` directly if needed. |
| `wt.to_protocol()` | Build a frozen `Protocol` IR object from the collected steps. |
| `wt.simulate()` | Run the simulator. Populates `wt.snapshots`. |
| `wt.compile(out_path)` | Render IR to `.xscr` at `out_path`. |
| `wt.labware_by_label(label)` | Find a placed labware by its author-given label. |

### Attributes

| Attribute | Meaning |
|---|---|
| `wt.name` / `wt.comment` | Protocol name and comment (rendered into `.xscr`). |
| `wt.slot_map: dict[(loc,pos)] -> list[Labware]` | Authoring-time slot state, bottom→top stacks. |
| `wt.valid_slots: set[(loc,pos)] \| None` | Workspace whitelist. `None` if no `from_workspace`. |
| `wt.workspace_name` | Set by `from_workspace`; `None` otherwise. |
| `wt.snapshots: list[Snapshot]` | Filled by `simulate()`. Indexed by step. |
| `wt.mca96: MCA96Head` | The MCA-96 pipetting head (always present). |
| `wt.gripper: Gripper` | The gripper (always present). |
| `wt.protocol_variables: dict[str, value]` | Author-declared FC variables. |
| `wt.sim_values: dict[str, value]` | Author-provided sim-time substitutions. |

## Labware classes

Ten behavioral families — one Python class per category. `Plate96`,
`MCA100Box`, etc. are thin convenience subclasses.

| Class | File | Category | Notes |
|---|---|---|---|
| `Plate`, `Plate96`, `Plate96Deep`, `Plate384` | `labware/plates.py` | `plate` | Auto-parallel pipettable. `Plate96` fixes 8×12; `Plate384` fixes 16×24. |
| `Trough`, `Trough25mL`, `Trough100mL`, `Waste` | `labware/troughs.py` | `trough` | Single-pool reservoir; `pool` attribute returns the lone Well. |
| `TipBox`, `MCA100Box`, `MCA200Box`, `FCA50Box`, `FCA200Box`, `FCA1000Box` | `labware/tipboxes.py` | `tip_box` | Carries `capacity_ul` and an `is_full: bool`. |
| `Adapter`, `EvaAdapter` | `labware/adapters.py` | `adapter` | Head accessory; not placed on a slot. |
| `MagnetRack` | `labware/magnet.py` | `magnet_rack` | Stacking destination; bestows `is_magnetized` on labware above. |
| `TubeRack` | `labware/tuberack.py` | `tube_rack` | Discrete tube positions exposed as wells. Per-tube state is v1.2. |
| `WashStation`, `WasteChute`, `Hotel`, `FixedDeck` | `labware/deckitems.py` | various | Deck items; carry geometry but no per-well reagent state. |

Construction signature (shared by all):

```python
Plate96(
    label: str,                                # author-given identifier
    *,
    catalog: str | None = None,                # FluentControl catalog name
    max_well_volume_ul: float | None = None,   # override parsed/family default
)
```

When the catalog index is built (the normal case) `catalog=` is **required**
— the constructor refuses to guess. When the index is empty (offline / CI)
`catalog=` is optional; the constructor synthesises a generic well grid
from the class's taxonomic shape.

### Common attributes

| Attribute | Type | Meaning |
|---|---|---|
| `lw.label` | `str` | Author-given identifier. |
| `lw.catalog_name` | `str` | FC catalog name (or `<offline:Class>` in offline mode). |
| `lw.slot` | `(str, int) \| None` | Worktable slot or `None` if not placed. |
| `lw.stack_below` | `list[Labware]` | Labware below this one in the slot's stack. |
| `lw.is_magnetized` | `bool` (property) | True iff a `MagnetRack` is below in the stack. |
| `lw.dim_mm` | `(x, y, z) \| None` | mm dimensions parsed from .xcmp. |
| `lw.site_offsets_mm` | `tuple[(x,y,z), ...]` | Per-site mm offsets if applicable. |
| `lw.wells` | `dict[str, Well]` | Wells keyed by address (`"A1"`, `"H12"`, …). |

### Common methods

| Method | Returns |
|---|---|
| `lw.well("A1")` | `Well` at the given address. |
| `lw.column(idx)` | List of wells in column `idx` (1-based). |
| `lw.row("A")` | List of wells in row "A". |
| `lw.all_wells()` | All wells. |
| `lw.fill_all(reagent, volume_ul)` | Set every well's contents to a single `(reagent, volume)` layer. **Twin-only** — does not emit IR. |

### `Well`

`fluentvibe/labware/base.py:42`

```python
@dataclass
class Well:
    address: str                              # 'A1', 'B12', …
    max_volume_ul: float
    layers: list[Layer]                       # bottom → top
    position_mm: tuple[float,float,float] | None   # parsed; offline = None
```

Attributes: `volume_ul` (sum of layers), `is_empty`. `add_layer(reagent, vol)`
implements the merge-or-push rule: if the existing top layer has the same
reagent (object identity), volume is merged; else a new layer is pushed.

### `Layer`

`fluentvibe/labware/base.py:34`

```python
@dataclass
class Layer:
    reagent: Reagent
    volume_ul: float
```

The simulator's job is to keep these layered through aspirate/dispense.

## `MCA96Head`

`fluentvibe/heads/mca96.py:42`

The MCA-96 head, accessed via `wt.mca96`. Methods emit IR; the simulator
reconstructs head + tip state.

| Method | IR emitted | Notes |
|---|---|---|
| `head.mount_adapter(adapter=None)` | `GetHeadAdapterStep` | Defaults to EVA via the catalog name `EVA[001]`. Pass an explicit `EvaAdapter` to override. |
| `head.drop_adapter(adapter=None)` | `DropHeadAdapterStep` | |
| `head.pick_up(tip_box)` | `PickUpTipsStep` | Simulator instantiates 96 fresh `Tip` objects with the box's `capacity_ul`. |
| `head.return_tips(tip_box=None)` | `SetTipsBackStep` | If `tip_box` is `None`, FluentControl returns to the source. |
| `head.aspirate(target, volume_ul, *, liquid_class)` | `AspirateStep` | `target` is a Labware (auto-parallel over wells). `liquid_class` is the **exact** FC liquid-class name, required. |
| `head.dispense(target, volume_ul, *, liquid_class)` | `DispenseStep` | |

### `Tip`

`fluentvibe/heads/mca96.py:20`

```python
@dataclass
class Tip:
    capacity_ul: float
    layers: list[Layer]
```

A tip gives back what was aspirated **last** first, the way a real tip does. Aspirating buffer and
then sample leaves the sample at the orifice, so a small dispense is sample. This matters for tip
re-use and carry-over.

## `Gripper`

`fluentvibe/gripper.py:14`

Accessed via `wt.gripper`. Moves labware between worktable slots, supports
stacking onto another labware.

```python
wt.gripper.move(labware, *, to=(loc, pos))    # plain slot move
wt.gripper.move(labware, *, onto=mag_rack)    # stack onto another labware
```

Exactly one of `to=` and `onto=` must be passed; the other raises `TypeError`.

`onto=` resolves to the target labware's *current* slot — so you can write
high-level intent ("put this on the magnet") without tracking which slot
the magnet rack lives on. The simulator updates the worktable's slot map
and re-derives `is_magnetized` for the moved labware.

The gripper emits three IR steps in sequence per move:

1. `CgaGetFingersStep`
2. `RgaTransferLabwareStep` (target slot)
3. `CgaDropFingersStep`

This matches FluentControl's convention.

## Magnets and beads

Magnetisation is a property of stacking, not a step: gripper-moving a plate `onto` a
`MagnetRack` sets its `is_magnetized`.

A magnet holds the beads, never the liquid, so every µl in the well can still be
aspirated. What the beads carry is modelled through reagent roles: a `bead_carrier`
dispensed into a well gives it a bead phase, an `analyte` binds to suspended beads on a
mix, and a mix in an `eluent` releases it again. Off the magnet, aspirating takes the
beads along.

```python
beads = Reagent("AMPure beads", role="bead_carrier")
dna = Reagent("DNA", role="analyte")
eluent = Reagent("EB", role="eluent")

head.dispense(plate, 36.0, liquid_class="Water Free Single")   # beads in: bead phase
head.mix(plate, 50.0, liquid_class="Water Mix")                # DNA binds to the beads
wt.gripper.move(plate, onto=rack)                              # beads held
head.aspirate(plate, 50.0, liquid_class="Water Free Single")   # supernatant, no DNA
```

A full example is [`examples/bead_cleanup_offline.py`](../examples/bead_cleanup_offline.py).

## Mixing

Liquids dispensed into a well lie on top of each other until something mixes them, and
the tip takes the upper one first. A `mix` step makes the well one liquid, and so does a
dispense at least twice the volume already there (a wash rinses the residue). If a
protocol aspirates part of a well whose contents were never mixed, the simulator says
so in a warning.

```python
head.dispense(plate, 100.0, liquid_class="Water Free Single")  # on top of what is there
head.mix(plate, 100.0, cycles=10, liquid_class="Water Mix")    # now one liquid
head.aspirate(plate, 100.0, liquid_class="Water Free Single")  # half of each component
```

## Loops and conditionals

```python
wt.declare_variable("cycles", 3)
wt.declare_variable("ph", 7)
wt.set_sim_value("cycles", 3)
wt.set_sim_value("ph", 7)

with wt.loop(times="cycles", name="Wash cycles"):
    head.aspirate(src, 10.0, liquid_class="Water Free Single")
    head.dispense(waste, 10.0, liquid_class="Water Free Single")
    with wt.conditional(left="ph", op=">=", right=7, name="Extra rinse"):
        head.aspirate(src, 5.0, liquid_class="Water Free Single")
        head.dispense(waste, 5.0, liquid_class="Water Free Single")
```

The renderer emits `<LoopGroup>` / `<ConditionalGroup>` blocks; the
simulator dispatches the body N times for loops and follows the
then-branch when the predicate is true. Sim-time values resolve
runtime-variable iteration counts and predicate operands. See
`examples/loop_conditional.py`.

## Compile and simulate

`wt.compile(path)` writes a `.xscr` file at `path` and returns a `Path`.

`wt.simulate()` walks the IR top-to-bottom and populates `wt.snapshots` —
one Snapshot per IR step, deep-copied so later mutations don't leak.

```python
wt.simulate()
# Inspect anywhere along the run:
wt.snapshots[5].labware("DestPlate").well("A1").layers
# Last snapshot reflects final state:
wt.snapshots[-1].mca_tips[0].volume_ul
```

See [docs/simulator.md](simulator.md) for what gets recorded and how to
query it.

## Chat-driven authoring (LangGraph)

`PromptAuthoringSession` and `PromptAuthoringService.author()` run the LM
authoring loop on a LangGraph state machine defined in
`fluentvibe/authoring/graph.py`. Nodes: `intent_nudge → model_call →
{dispatch_tools | extract_python} → validate_locally → {success | clarify |
fail}`. Repair-lock and grounding-gate live as conditional edges so the
existing test contract in `tests/test_authoring_session.py` is preserved.

### LangSmith tracing (opt-in)

Tracing is off by default. Set these env vars before running the chat or
calling `service.author()` to stream every node call to LangSmith:

```powershell
$env:LANGCHAIN_TRACING_V2 = 'true'
$env:LANGCHAIN_API_KEY = '<your LangSmith key>'
$env:LANGCHAIN_PROJECT = 'fluentvibe-authoring'   # optional project name
```

Each session/run produces a hierarchical trace: the top-level invocation
contains one span per graph node, and `model_call` spans contain the raw
ChatOpenAI request/response. Useful for debugging "why did the model do X" —
you can see the exact tool calls, repair-lock blocks, and grounding nudges in
sequence.

When the env vars are unset, LangChain emits no telemetry and the local
authoring path is unchanged.
