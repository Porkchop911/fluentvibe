"""Magnetic bead cleanup of a 96-well PCR plate. Simulates without FluentControl.

Bind DNA to beads, pull the beads to a magnet, wash twice with ethanol, dry, elute into a new plate.
The simulator tracks every well, including what is bound to the beads, and stops at the first
step that could not work (missing tips, too little liquid, an occupied position, ...).

    python examples/bead_cleanup_offline.py
    fluentvibe replay examples/bead_cleanup_offline.py -o cleanup.html   # deck and wells, step by step

For a protocol that compiles to .xscr, see ampure_xp_cleanup_96.py (needs a FluentControl install).
"""

from fluentvibe import FCA200Box, Layer, MagnetRack, MCA200Box, Plate96, Reagent, Trough, Worktable

COLUMNS = 12
SAMPLE_UL, BEADS_UL, ETHANOL_UL, ELUTION_UL = 20.0, 36.0, 150.0, 40.0
DNA_UL = 2.0            # the part of the sample that is DNA
RESIDUE_UL = 5.0        # left in the well so the tips do not touch the beads
WATER, MIX = "Water Free Single", "Water Mix"


def build_worktable() -> Worktable:
    buffer, dna = Reagent("PCR buffer"), Reagent("DNA", role="analyte")
    beads, ethanol = Reagent("Beads", role="bead_carrier"), Reagent("70% ethanol")
    elution = Reagent("Elution buffer", role="eluent")

    wt = Worktable(name="Bead cleanup", comment="96 PCR products, two ethanol washes")

    wt.group("Setup")
    sample = wt.place(Plate96("Samples"), "Site", 1)
    eluate = wt.place(Plate96("Eluates"), "Site", 2)
    magnet = wt.place(MagnetRack("Magnet"), "Site", 3)
    mca_tips = wt.place(MCA200Box("Tips 1"), "Site", 4)
    clean_tips = wt.place(MCA200Box("Tips 2"), "Site", 5)
    fca_tips = wt.place(FCA200Box("Channel tips"), "Site", 6)
    waste = wt.place(Trough("Waste"), "Site", 7)
    bead_trough = wt.place(Trough("Bead trough"), "Site", 8)
    ethanol_trough = wt.place(Trough("Ethanol trough"), "Site", 9)
    elution_trough = wt.place(Trough("Elution trough"), "Site", 10)

    sample.fill_all(buffer, SAMPLE_UL - DNA_UL)
    for well in sample.wells.values():
        well.layers.append(Layer(reagent=dna, volume_ul=DNA_UL))
    bead_trough.fill_all(beads, 96 * BEADS_UL * 1.1)
    ethanol_trough.fill_all(ethanol, 96 * ETHANOL_UL * 2 * 1.1)
    elution_trough.fill_all(elution, 96 * ELUTION_UL * 1.1)

    fca, mca = wt.liha, wt.mca96

    def add(trough: Trough, volume_ul: float) -> None:
        """Eight channels, column by column, from a trough into the sample plate."""
        fca.get_tips(fca_tips)
        with wt.loop(times=COLUMNS, name="Columns", loop_variable="col"):
            fca.aspirate(trough, volume_ul, liquid_class=WATER)
            fca.dispense(sample, volume_ul, liquid_class=WATER, well_offset="(col-1)*8")
        fca.drop_tips()

    def discard(volume_ul: float) -> None:
        mca.pick_up(mca_tips)
        mca.aspirate(sample, volume_ul, liquid_class=WATER)
        mca.empty_tips(waste, volume_ul, liquid_class=WATER)
        mca.return_tips(mca_tips)

    wt.group("Add beads")
    add(bead_trough, BEADS_UL)

    wt.group("Mix and bind DNA")
    mca.mount_adapter()
    mca.pick_up(mca_tips)
    mca.mix(sample, SAMPLE_UL + BEADS_UL - RESIDUE_UL, cycles=10, liquid_class=MIX)
    mca.return_tips(mca_tips)
    wt.wait(duration_seconds=300)

    wt.group("Move to magnet, remove supernatant")
    wt.gripper.move(sample, onto=magnet)
    wt.wait(duration_seconds=120)
    discard(SAMPLE_UL - DNA_UL + BEADS_UL - RESIDUE_UL)     # the DNA stays on the beads

    for wash in (1, 2):
        wt.group(f"Wash {wash}: add ethanol")
        add(ethanol_trough, ETHANOL_UL)
        wt.group(f"Wash {wash}: remove ethanol")
        wt.wait(duration_seconds=30)
        discard(ETHANOL_UL)

    wt.group("Remove the last ethanol, let the beads dry")
    discard(RESIDUE_UL)     # otherwise it ends up in the eluate
    wt.wait(duration_seconds=300)

    wt.group("Off the magnet, add elution buffer")
    wt.gripper.move(sample, to=("Site", 1))
    add(elution_trough, ELUTION_UL)

    wt.group("Mix and release DNA")
    mca.pick_up(mca_tips)
    mca.mix(sample, ELUTION_UL - RESIDUE_UL, cycles=10, liquid_class=MIX)
    mca.return_tips(mca_tips)
    wt.wait(duration_seconds=120)

    wt.group("Back to magnet, collect the clean DNA")
    wt.gripper.move(sample, onto=magnet)
    wt.wait(duration_seconds=120)
    mca.pick_up(clean_tips)
    mca.aspirate(sample, ELUTION_UL - RESIDUE_UL, liquid_class=WATER)
    mca.dispense(eluate, ELUTION_UL - RESIDUE_UL, liquid_class=WATER)
    mca.return_tips(clean_tips)
    mca.drop_adapter()
    return wt


if __name__ == "__main__":
    worktable = build_worktable()
    worktable.simulate()
    well = worktable.snapshots[-1].labware("Eluates").well("A1")
    print(f"{len(worktable.snapshots)} steps simulated. Eluate A1 holds {well.volume_ul:.1f} ul:")
    for layer in well.layers:
        print(f"  {layer.volume_ul:6.2f} ul {layer.reagent.name}")
