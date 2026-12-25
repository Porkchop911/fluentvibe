"""What was mixed stays mixed: dilutions, washes and tip contents add up the way they do at the bench."""

from __future__ import annotations

import random

import pytest

from fluentvibe import (
    FCA200Box,
    Layer,
    MagnetRack,
    MCA200Box,
    Plate96,
    Reagent,
    SimulationError,
    Trough,
    Worktable,
)
from fluentvibe.liquid import draw, mix, pour

WATER, MIX = "Water Free Single", "Water Mix"


def _fractions(wt, label: str, address: str = "A1") -> dict[str, float]:
    well = wt.snapshots[-1].labware(label).well(address)
    out: dict[str, float] = {}
    for layer in well.layers:
        out[layer.reagent.name] = out.get(layer.reagent.name, 0.0) + layer.volume_ul / well.volume_ul
    return out


def _dilution(mixing: bool) -> Worktable:
    dye, water = Reagent("Dye"), Reagent("Water")
    wt = Worktable(name="1:2 dilution")
    wt.group("Setup")
    plates = [wt.place(Plate96(name), "Site", i) for i, name in enumerate("ABCD", start=1)]
    tips = wt.place(MCA200Box("Tips"), "Site", 9)
    plates[0].fill_all(dye, 200.0)
    for plate in plates[1:]:
        plate.fill_all(water, 100.0)
    head = wt.mca96
    head.mount_adapter()
    head.pick_up(tips)
    for source, target in zip(plates, plates[1:]):
        head.aspirate(source, 100.0, liquid_class=WATER)
        head.dispense(target, 100.0, liquid_class=WATER)
        if mixing:
            head.mix(target, 100.0, cycles=10, liquid_class=MIX)
    head.return_tips(tips)
    head.drop_adapter()
    wt.simulate()
    return wt


def test_dilution_series_halves_at_every_step():
    wt = _dilution(mixing=True)
    assert [_fractions(wt, p)["Dye"] for p in "ABCD"] == pytest.approx([1.0, 0.5, 0.25, 0.125])
    assert not wt.simulation_report.warnings


def test_forgotten_mix_keeps_layers_apart_and_is_reported():
    wt = _dilution(mixing=False)
    assert _fractions(wt, "B") == {"Water": 1.0}  # the dye on top was drawn off again
    assert any("'B' holds liquids that were not mixed (Dye over Water)" in w for w in wt.simulation_report.warnings)


def test_last_liquid_into_the_tip_comes_out_first():
    a, b = Reagent("A"), Reagent("B")
    wt = Worktable(name="Two liquids in one tip")
    wt.group("Setup")
    first, second = wt.place(Trough("First"), "Site", 1), wt.place(Trough("Second"), "Site", 2)
    plate = wt.place(Plate96("Plate"), "Site", 3)
    tips = wt.place(FCA200Box("Tips"), "Site", 4)
    first.fill_all(a, 1000.0)
    second.fill_all(b, 1000.0)
    wt.liha.get_tips(tips)
    wt.liha.aspirate(first, 20.0, liquid_class=WATER)
    wt.liha.aspirate(second, 10.0, liquid_class=WATER)
    wt.liha.dispense(plate, 10.0, liquid_class=WATER, well_offset=0)
    wt.simulate()
    assert _fractions(wt, "Plate") == {"B": 1.0}


def test_wash_rinses_the_residue():
    """A large dispense mixes with the little that is left; a small addition stays on top until a mix."""
    buffer, ethanol = Reagent("Buffer"), Reagent("Ethanol")
    wt = Worktable(name="Wash")
    wt.group("Setup")
    plate = wt.place(Plate96("Plate"), "Site", 1)
    trough, waste = wt.place(Trough("Ethanol trough"), "Site", 2), wt.place(Trough("Waste"), "Site", 3)
    tips = wt.place(MCA200Box("Tips"), "Site", 4)
    plate.fill_all(buffer, 5.0)
    trough.fill_all(ethanol, 96 * 95.0)
    head = wt.mca96
    head.mount_adapter()
    head.pick_up(tips)
    head.aspirate(trough, 95.0, liquid_class=WATER)
    head.dispense(plate, 95.0, liquid_class=WATER)
    head.aspirate(plate, 95.0, liquid_class=WATER)
    head.empty_tips(waste, 95.0, liquid_class=WATER)
    wt.simulate()
    assert _fractions(wt, "Plate") == pytest.approx({"Buffer": 0.05, "Ethanol": 0.95})


def _bound_dna(*, elution_mixes: int = 1, elute_on_magnet: bool = True, wash_all: bool = True) -> Worktable:
    buffer, dna = Reagent("Buffer"), Reagent("DNA", role="analyte")
    beads, eluent = Reagent("Beads", role="bead_carrier"), Reagent("EB", role="eluent")
    wt = Worktable(name="Bind and elute")
    wt.group("Setup")
    plate, out = wt.place(Plate96("Plate"), "Site", 1), wt.place(Plate96("Out"), "Site", 2)
    magnet = wt.place(MagnetRack("Magnet"), "Site", 3)
    bead_plate, eluent_plate = wt.place(Plate96("Bead plate"), "Site", 4), wt.place(Plate96("EB plate"), "Site", 5)
    waste, tips = wt.place(Trough("Waste"), "Site", 6), wt.place(MCA200Box("Tips"), "Site", 7)
    plate.fill_all(buffer, 18.0)
    for well in plate.wells.values():
        well.layers.append(Layer(reagent=dna, volume_ul=2.0))
    bead_plate.fill_all(beads, 40.0)
    eluent_plate.fill_all(eluent, 40.0)
    head = wt.mca96
    head.mount_adapter()
    head.pick_up(tips)
    head.aspirate(bead_plate, 40.0, liquid_class=WATER)
    head.dispense(plate, 40.0, liquid_class=WATER)
    head.mix(plate, 50.0, liquid_class=MIX)
    head.mix(plate, 50.0, liquid_class=MIX)
    wt.gripper.move(plate, onto=magnet)
    head.aspirate(plate, 58.0 if wash_all else 55.0, liquid_class=WATER)
    head.empty_tips(waste, 58.0 if wash_all else 55.0, liquid_class=WATER)
    wt.gripper.move(plate, to=("Site", 1))
    head.aspirate(eluent_plate, 40.0, liquid_class=WATER)
    head.dispense(plate, 40.0, liquid_class=WATER)
    for _ in range(elution_mixes):
        head.mix(plate, 30.0, liquid_class=MIX)
    if elute_on_magnet:
        wt.gripper.move(plate, onto=magnet)
    head.aspirate(plate, 35.0, liquid_class=WATER)
    head.dispense(out, 35.0, liquid_class=WATER)
    wt.simulate()
    return wt


@pytest.mark.parametrize("mixes", [1, 2, 3])
def test_more_mixing_during_elution_does_not_bind_the_dna_again(mixes):
    wt = _bound_dna(elution_mixes=mixes)
    assert _fractions(wt, "Out")["DNA"] == pytest.approx(2 / 42)
    assert not wt.snapshots[-1].labware("Plate").well("A1").bead_phase.bound


def test_leftover_bead_buffer_shows_up_in_the_eluate():
    fractions = _fractions(_bound_dna(wash_all=False), "Out")
    assert fractions["Beads"] == pytest.approx(3 * 40 / 58 / 45)
    # On the magnet that is only their buffer: the beads stayed behind.
    assert _bound_dna(wash_all=False).snapshots[-1].labware("Out").well("A1").bead_phase is None


def test_eluate_taken_off_the_magnet_carries_beads():
    wt = _bound_dna(elute_on_magnet=False)
    assert wt.snapshots[-1].labware("Out").well("A1").bead_phase.present


def test_nothing_is_lost_or_created():
    rng = random.Random(7)
    reagents = [Reagent(f"R{i}") for i in range(4)]
    vessels: list[list[Layer]] = [[Layer(r, 100.0)] for r in reagents] + [[], []]
    for number in range(1, 400):
        source, target = rng.sample(vessels, 2)
        portion = draw(source, rng.uniform(0, 60))
        pour(target, portion)
        if rng.random() < 0.4:
            mix(target, number)
    for reagent in reagents:
        total = sum(layer.volume_ul for vessel in vessels for layer in vessel if layer.reagent is reagent)
        assert total == pytest.approx(100.0)
    assert all(layer.volume_ul >= 0 for vessel in vessels for layer in vessel)


def test_mix_still_needs_enough_liquid():
    wt = Worktable(name="Too little")
    wt.group("Setup")
    plate, tips = wt.place(Plate96("Plate"), "Site", 1), wt.place(MCA200Box("Tips"), "Site", 2)
    plate.fill_all(Reagent("Buffer"), 20.0)
    wt.mca96.mount_adapter()
    wt.mca96.pick_up(tips)
    wt.mca96.mix(plate, 50.0, liquid_class=MIX)
    with pytest.raises(SimulationError, match="50.00 uL requested"):
        wt.simulate()
