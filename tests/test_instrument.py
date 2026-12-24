from __future__ import annotations

from fluentvibe import MCA100Box, Plate96, Reagent, Worktable
from fluentvibe.instrument import PLACEHOLDER


def _compile(path) -> str:
    wt = Worktable(name="Instrument")
    wt.workspace_name, wt.workspace_guid = "Demo", "11111111-1111-1111-1111-111111111111"
    wt.group("Transfer")
    plate = wt.place(Plate96("Plate", catalog="96 Well Flat"), "Nest61mm_Pos", 1)
    tips = wt.place(MCA100Box("Tips", catalog="MCA96, 100ul, Box"), "Nest61mm_Pos", 2)
    plate.fill_all(Reagent("Buffer"), 50.0)
    head = wt.mca96
    head.mount_adapter()
    head.pick_up(tips)
    head.aspirate(plate, 10.0, liquid_class="Water Free Single")
    head.dispense(plate, 10.0, liquid_class="Water Free Single")
    head.return_tips(tips)
    head.drop_adapter()
    return wt.compile(path).read_text(encoding="utf-8-sig")


def test_compiled_ids_use_the_configured_instrument(tmp_path, monkeypatch):
    monkeypatch.delenv("FLUENTVIBE_INSTRUMENT", raising=False)
    assert PLACEHOLDER in _compile(tmp_path / "default.xscr")
    monkeypatch.setenv("FLUENTVIBE_INSTRUMENT", "TECAN,FLUENT,1234567890")
    text = _compile(tmp_path / "mine.xscr")
    assert "TECAN,FLUENT,1234567890" in text and PLACEHOLDER not in text
