# Simulator

`fluentvibe/simulator/`

The simulator is the introspection engine. Author method calls produce IR;
the simulator reads the IR and rebuilds world state, freezing a `Snapshot`
after each step. The simulator does not run during authoring — it runs when
you call `wt.simulate()`.

```
[ wt.protocol_ir (list[Step]) ]
       │  Simulator(wt).run()
       ▼
+----------------------+
| step 0: AddLabware   |  → snapshot 0
| step 1: AddLabware   |  → snapshot 1
| step 2: PickUpTips   |  → snapshot 2
| step 3: Aspirate     |  → snapshot 3
| step 4: Dispense     |  → snapshot 4
+----------------------+
       │
       ▼
wt.snapshots: list[Snapshot]
```

Files:

| File | What lives here |
|---|---|
| `walk.py` | The `Simulator` class. Step dispatch, layered aspirate/dispense math, gripper move logic. |
| `snapshots.py` | The `Snapshot` dataclass and `take_snapshot` helper. |
| `invariants.py` | Exception hierarchy (`SimulationError` and its subclasses). |
| `report.py` | Coverage accounting plus structured `status` / `failure` reporting. |

## `Simulator.run()`

`fluentvibe/simulator/walk.py:53`

1. Clear `wt.snapshots`.
2. Build a fresh `Protocol` IR via `wt.to_protocol()`.
3. For every step in every group, `_dispatch(step)`.
4. After each `_dispatch`, take a Snapshot and append it.

Twin state held during the walk:

| Field | Meaning |
|---|---|
| `_slot_map` | Fresh slot map keyed on `(loc, pos)`, bottom→top stacks. |
| `_twin` | Maps catalog label → twin Labware instance. |
| `_mca_adapter_label` | The currently-mounted MCA adapter, or `None`. |
| `_mca_tips` | List of 96 `Tip` instances when tips are picked up; empty otherwise. |
| `_mca_tip_box_label` | Tip box currently sourced from. |

The twin Labware is a deep copy of the author-side Labware, taken when its
`AddLabware` step is walked (`_on_add_labware` looks the original up by label
and copies it, including initial `fill_all()` layers and tips). The walk never
mutates the authored objects, so **author-side state after `simulate()` is
still the authored initial state**, and calling `simulate()` twice gives the
same result. Read simulated results from `wt.snapshots` (for example
`wt.snapshots[-1].labware("Dest")`) or `wt.simulation_report`.

Variable maps work the same way: `SetVariable` / `ImportVariables` steps write
into `wt.protocol_variables` / `wt.sim_values` while walking, and both maps are
restored when the run ends. The values after each step are recorded in
`Snapshot.variables`.

## Step dispatch

`fluentvibe/simulator/walk.py:62`

| IR step type | Twin effect |
|---|---|
| `AddLabwareStep` | Lookup the labware by label, push to slot. Raises `OccupiedSlotError` if slot is already occupied. |
| `RemoveLabwareStep` | Remove labware from slot. |
| `GetHeadAdapterStep` | Set `_mca_adapter_label`. |
| `DropHeadAdapterStep` | Clear `_mca_adapter_label`. |
| `PickUpTipsStep` | Validate adapter mounted; validate tip box is full; instantiate 96 fresh `Tip(capacity_ul=...)`. Raises `MissingAdapterError` / `MissingTipsError` on failure. |
| `SetTipsBackStep` | Clear `_mca_tips`. Mark source tip box as full. |
| `AspirateStep` | Pre-checks (adapter + tips); auto-parallel over all wells of the target labware; subtract from each well, push onto matching tip. |
| `DispenseStep` | Pre-check (tips); auto-parallel over wells; take the volume from each tip's orifice end, pour it into each well. |
| `RgaTransferLabwareStep` | Pop labware from current slot, push onto destination slot. Recompute `is_magnetized` automatically (derived from `stack_below`). |
| `CgaGetFingersStep` / `CgaDropFingersStep` | No-ops in the twin (gripper finger pickup/drop don't change worktable state). |
| `LoopStep` | Resolve iteration count (literal int OR sim-time variable); `_dispatch` each child step that-many times. Raises `MissingSimValueError` if the variable has no sim-time value. |
| `ConditionalStep` | Resolve `left_variable` and `right_value` to sim-time values; evaluate `==`/`!=`/`<`/`<=`/`>`/`>=`; dispatch `then_steps` or `else_steps`. |
| `SubRoutineStep` | Opaque pass-through (v1.1: subroutine bodies are external `.smt` files, not parsed). |
| Anything else | Snapshot only — no twin change. (Wait, Comment, UserPrompt, Timers, ExportVariable, ImportVariable, QueryVariable, ExecuteApplication, Delay, SetLocation, …) |

## Liquid in a well

`fluentvibe/liquid.py`

A well's contents are a list of layers, bottom to top; a tip's are a list from deep inside to the
orifice. Both ends of the list work the same way: a draw takes from the end, a pour adds at the end.

Neighbouring layers that carry the same blend number are one homogeneous liquid. Taking 10 µl out of a
mixed 100 µl well takes a tenth of every component, not the top one. A pure layer has no number.

Three things make a liquid homogeneous:

| Event | Why |
|---|---|
| A `mix` step | what it is for |
| Entraining beads on an aspirate off the magnet | the beads and their bound analyte come up with the liquid |
| A dispense at least twice the volume already in the well | a wash picks up the residue under it |

Anything else stays a layer of its own. If a protocol then aspirates part of that well, the simulator
warns that the liquids were never mixed and names them in the order the tip meets them — a dilution
series without mix steps gets the dye straight back out again, which is what the real robot would do.

    well.layers.append(Layer(reagent, volume_ul)) # push new layer
```

Identity (`is`) — not name equality — is what controls merge. Two
`Reagent("Buffer")` calls produce two different reagents and would push
two layers.

## Magnet-aware aspirate

`is_magnetized` is a **derived property** (not stored state):

```python
@property
def is_magnetized(self) -> bool:        # fluentvibe/labware/base.py:240
    return any(isinstance(x, MagnetRack) for x in self.stack_below)
```

The simulator updates `stack_below` whenever the gripper moves the labware
(`_on_gripper_move` in `walk.py:140` captures `list(dest_stack)` *before*
appending). So the moment a plate is gripper-moved onto a `MagnetRack`,
its `is_magnetized` flips True; gripper-moving it off flips it False.

A magnet holds the beads, not the liquid: every µl in the well is still aspirable. What the magnet
changes is that the beads and whatever analyte is bound to them stay behind, and that liquid drawn
off a magnetised plate carries no beads into the tip.

## Snapshots

`fluentvibe/simulator/snapshots.py`

```python
@dataclass
class Snapshot:
    step_index: int
    step: Step                                       # the IR step that produced this snapshot
    slot_map: dict[(loc,pos)] -> list[Labware]       # deep-copied
    mca_adapter_label: str | None
    mca_tips: list[Tip]                              # deep-copied
    mca_tip_box_label: str | None

    def labware(self, label: str) -> Labware: ...    # find by label across stacks
```

Snapshots are written by `take_snapshot` (`snapshots.py:39`), which
`copy.deepcopy`s the slot map and the tip list. This is the layer that
isolates history from later mutations of the twin.

## Report Contract

Every `wt.simulate()` call populates `wt.simulation_report`.

- `status`: `passed`, `passed_with_opaque`, or `failed`
- `failure`: `None` on success, otherwise a structured object with
  `category`, `exception_type`, `message`, and optional step metadata
- `unsupported_command_ids`: opaque command counts keyed by command id

Current failure categories are machine-oriented: `workspace_binding`,
`workspace_slot`, `catalog`, `opaque_policy`, `coverage_policy`,
`liquid_state`, `tip_state`, `adapter_state`, `runtime_variable`, and
`simulation_state`.

For decompiled validation, prefer `wt.simulate(strict=True,
fail_on_opaque=True)` or the equivalent CLI flags so unsupported
runtime steps fail as a gate instead of surfacing only as
`passed_with_opaque`.

Cost: each snapshot deep-copies the full slot map + tips. For typical
protocols (<200 steps) this is fine. Long protocols with many large tubeRacks
may want a v1.2 optimisation (reference counting / structural sharing).

## Sim-time variables

When a `LoopStep`, `ConditionalStep`, or `ImportVariableStep` references a
runtime variable, the simulator must know the value to walk the right path.
Authors provide values via:

```python
wt.set_sim_value("cycles", 3)          # for a LoopStep with iterations='cycles'
wt.set_sim_value("ph", 7.4)            # for a Conditional with left_variable='ph'
wt.set_sim_value("imported_count", 12) # for an ImportVariableStep target
```

Resolution order in `_resolve_sim_value`:

1. `wt.sim_values[name]` — author-provided.
2. `wt.protocol_variables[name]` — declared via `wt.declare_variable(...)`.
3. Otherwise → `MissingSimValueError`.

This ensures the simulator never silently assumes a value.

## Physical invariants

`fluentvibe/simulator/invariants.py`

All raise during `simulate()`. All inherit from `SimulationError`.

| Exception | When |
|---|---|
| `MissingTipsError` | Aspirate / dispense / mix attempted with no tips on the head, or pickup from a non-tip-box, or pickup from an empty tip box. |
| `MissingAdapterError` | MCA pickup or aspirate without a head adapter mounted. |
| `InsufficientVolumeError` | Aspirate request exceeds available volume in the well (after skipping pinned layers if magnetized). |
| `OverdrawError` | Tip cannot dispense more than it holds; or dispense would overflow `well.max_volume_ul`. |
| `OccupiedSlotError` | `AddLabwareStep` lands on an occupied slot. |
| `CannotAspirateError` | Reserved for explicit "you can't aspirate this layer" errors (currently delivered as `InsufficientVolumeError` for pinned-only wells; see [docs/development.md](development.md) for the v1.2 split). |
| `MissingSimValueError` | A runtime variable's sim-time value is required and not provided. |
| `InvalidSlotError` | `place()` targets a `(location, position)` outside the workspace's `valid_slots` whitelist. |

These are physics, not domain rules. The simulator never knows what
"AMPure cleanup should look like" — it only enforces what's physically
possible.

## Cross-contamination findings

`fluentvibe/simulator/contamination.py`

Every well that starts with an `analyte` reagent is its own sample origin
(`"<labware>:<well>"`). Origins travel with liquid: a tip that aspirates from or
mixes in a sample well carries that well's origins, and anything it dispenses
carries them into the destination (`Well.sample_origins`, `Tip.sample_origins`).
MCA tips set back into a box remember their origins when picked up again.

| Finding | When |
|---|---|
| `cross_sample_tip_reuse` | A tip aspirates from or mixes in a well containing a sample it has not already touched. |
| `sample_carryover_into_reagent` | A tip that touched a sample aspirates from or mixes in a sample-free well (a shared reagent source). |

A second lineage, `Well.liquid_origins` (fed by `Tip.load_origins`), follows
only liquid that was actually aspirated and dispensed, not residue on a reused
tip. The rubric's `pooling_performed` uses it: when the source document pools
samples, some well must end up with liquid from two or more samples.

Dispense is treated as non-contact, so reusing tips to dispense a reagent into
every sample from above is clean. Waste labware is ignored. Findings never
raise: they are recorded on `SimulationReport.contamination_events` (first 50)
and `contamination_counts`, summarised in `warnings`, surfaced to the authoring
model as `tip_hygiene` in `simulate_python_draft` results, and scored by the
rubric's `no_cross_contamination` invariant. Protocols without an `analyte`
reagent produce no findings.

## What the simulator does **not** do

- **Liquid-class–driven volume corrections.** The IR carries `liquid_class`
  on aspirate/dispense, but the simulator treats volumes literally —
  no liquid-class-induced over/under-aspirate.
- **Tip wash modelling.** A `WashStation` is a labware destination but no
  reagent state is tracked there.
- **Subroutine descent.** External `.smt` subroutines are not parsed.
- **Time / kinetics.** Wait/Delay/Timer steps are snapshot-only; the
  simulator has no clock.
- **Collision detection.** mm geometry is exposed but unused.

## Common patterns

### Verify the final state

```python
wt.simulate()
final = wt.snapshots[-1].labware("DestPlate")
assert final.well("A1").volume_ul == 20.0
```

### Walk to a specific step

```python
wt.simulate()
asp_snap = next(
    s for s in wt.snapshots
    if type(s.step).__name__ == "AspirateStep"
)
print(asp_snap.mca_tips[0].layers)
```

### Check magnet state changes

```python
transfer_snaps = [
    s for s in wt.snapshots
    if type(s.step).__name__ == "RgaTransferLabwareStep"
]
plate_after_first = transfer_snaps[0].labware("Plate")
assert plate_after_first.is_magnetized is True
```
