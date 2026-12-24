"""Shared fixtures.

Tests marked ``deck`` author against a named FluentControl workspace. On a
machine whose catalog index resolves that workspace they use the real data.
Everywhere else (CI included) a small made-up catalog stands in: a few
workspaces, common labware with round dimensions, and one liquid class. It
exercises the authoring, simulation and compile logic; it says nothing about
real deck geometry.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

from fluentvibe.catalog import catalog as catalog_module
from fluentvibe.catalog import xcmp as xcmp_module
from fluentvibe.catalog.catalog import (
    INDEX_SCHEMA_VERSION,
    index_exists,
    open_index,
    resolve_workspace_by_name,
)
from fluentvibe.catalog.inference import component_taxonomy
from fluentvibe.catalog.xcmp import XcmpCavity, XcmpComponent, XcmpPipettable, XwspWorkspace

# name -> (guid, {location: number of positions})
_WORKSPACES = {
    "SAT_Fluent_780_Rev3": (
        "291ba293-6361-4f8f-aa8d-7c2643d3f096",
        {"Nest61mm_Pos": 10, "Nest7mm_Pos": 6, "WS_100ml_1": 3},
    ),
    "SAT_Fluent_780_Rev4": (
        "2baf8c89-406a-455a-9a91-6378fc41a0a5",
        {"Nest61mm_Pos": 10, "Nest7mm_Pos": 6, "WS_100ml_1": 3},
    ),
    "780_Empty": ("00000000-0000-4000-8000-000000000780", {"Nest61mm_Pos": 10}),
}

# name -> (category, functional group, footprint, columns, rows)
_LABWARE = {
    "96 Well Flat": ("plate", "Labware.Microplate", "SBS", 12, 8),
    "96_ABgene_SuperPlate_Thermo_AB2800": ("plate", "Labware.Microplate", "SBS", 12, 8),
    "100ml Trough 156mm": ("trough", "Labware.Trough", "Trough_100ml", 1, 8),
    "100ml": ("trough", "Labware.Trough", "Trough_100ml", 1, 8),
    "100ml Trough Double": ("trough", "Labware.Trough", "Trough_100ml", 1, 8),
    "25ml_short": ("trough", "Labware.Trough", "Trough_25ml", 1, 8),
    "60ml SBS MCA96": ("trough", "Labware.Trough", "SBS", 12, 8),
    "300ml SBS": ("trough", "Labware.Trough", "SBS", 12, 8),
    "MCA96, 100ul, Box": ("tip_box", "Labware.MCA96 DiTi", "SBS", 12, 8),
    "MCA96, 200ul, Box": ("tip_box", "Labware.MCA96 DiTi", "SBS", 12, 8),
    "MCA96, 200ul": ("tip_box", "Labware.MCA96 Adapter DiTi", "SBS", 12, 8),
    "MCA96, 500ul, Box": ("tip_box", "Labware.MCA96 DiTi", "SBS", 12, 8),
    "FCA, 200ul SBS": ("tip_box", "Labware.FCA DiTi", "SBS", 12, 8),
    "FCA, 1000ul SBS": ("tip_box", "Labware.FCA DiTi", "SBS", 12, 8),
    "LV_Alpaqua_A000350": ("magnet_rack", "Labware.Miscellaneous", "SBS", 0, 0),
    "24 Magnet Plate": ("magnet_rack", "Labware.Miscellaneous", "SBS", 0, 0),
    "MCA Thru Deck Waste Chute": ("waste_chute", "Labware.Wash and Waste", None, 0, 0),
    "Landscape Nest Magnet Teleshake Segment": ("fixed_deck", "Carrier.Deck Segment", None, 0, 0),
}
_LIQUID_CLASS = "Water Free Single"
_HEADS = ("Mca96", "Mca384", "Fca")


class _WellCavity(XcmpCavity):
    volume_ul = 350.0


def _component(name: str, path: Path) -> XcmpComponent:
    _, group, footprint, columns, rows = _LABWARE[name]
    wells = None
    if columns:
        wells = XcmpPipettable(
            x_wells=columns,
            y_wells=rows,
            x_spacing_mm=9.0,
            y_spacing_mm=-9.0,
            first_well_mm=(10.0, 70.0, 10.0),
            cavity=_WellCavity("Cylinder"),
        )
    return XcmpComponent(
        guid=path.stem,
        name=name,
        file_path=path,
        dim_mm=(127.0, 85.0, 40.0),
        functional_group=group,
        footprint=footprint,
        pipettable=wells,
    )


def _workspace(name: str, path: Path) -> XwspWorkspace:
    guid, locations = _WORKSPACES[name]
    return XwspWorkspace(
        guid=guid,
        name=name,
        file_path=path,
        base_worktable_guid=None,
        base_worktable_name=None,
        occupants=(),
        available_sites=tuple(
            ((carrier, index), location)
            for carrier, (location, count) in enumerate(locations.items())
            for index in range(count)
        ),
        location_names=tuple(locations),
        referenced_labware_names=(),
    )


def _write_index(root: Path) -> tuple[Path, dict[Path, object]]:
    index = root / "install_index.db"
    parsed: dict[Path, object] = {}
    with open_index(index) as conn:
        conn.execute(
            "INSERT INTO install VALUES (?, 'synthetic', '2026-01-01', ?)",
            (str(root), INDEX_SCHEMA_VERSION),
        )
        for number, (name, spec) in enumerate(_LABWARE.items()):
            category, group, footprint, columns, rows = spec
            path = root / f"labware-{number}.xcmp"
            parsed[path] = _component(name, path)
            _, kind, subtype = component_taxonomy(group)
            conn.execute(
                "INSERT INTO components (guid, name, category, file_path, grid_x, grid_y, "
                "dim_x_mm, dim_y_mm, dim_z_mm, functional_group, component_kind, "
                "component_subtype, footprint) VALUES (?,?,?,?,?,?,127,85,40,?,?,?,?)",
                (path.stem, name, category, str(path), columns or None, rows or None,
                 group, kind, subtype, footprint),
            )
        for name, (guid, _) in _WORKSPACES.items():
            path = root / f"{name}.xwsp"
            parsed[path] = _workspace(name, path)
            conn.execute("INSERT INTO workspaces VALUES (?, ?, ?)", (guid, name, str(path)))
        conn.execute(
            "INSERT INTO liquid_classes VALUES ('lc-1', ?, 'Mca96', ?, ?)",
            (_LIQUID_CLASS, json.dumps(_HEADS), str(root / "lc-1.xlqc")),
        )
        conn.executemany(
            "INSERT INTO liquid_class_heads VALUES ('lc-1', ?)", [(head,) for head in _HEADS]
        )
        conn.commit()
    return index, parsed


def _real_deck_available() -> bool:
    return index_exists() and all(resolve_workspace_by_name(name) for name in _WORKSPACES)


@pytest.fixture(scope="session")
def _synthetic_catalog(tmp_path_factory):
    return _write_index(tmp_path_factory.mktemp("synthetic_catalog"))


@pytest.fixture(autouse=True)
def _deck_catalog(request, monkeypatch):
    if request.node.get_closest_marker("deck") is None or _real_deck_available():
        return
    index, parsed = request.getfixturevalue("_synthetic_catalog")
    monkeypatch.setattr(catalog_module, "DEFAULT_INDEX_PATH", index)
    # Modules import the parsers by name, so replace every reference.
    for attribute in ("load_xcmp", "load_xwsp"):
        real = getattr(xcmp_module, attribute)

        def load(path, _real=real):
            return parsed.get(Path(path)) or _real(path)

        for name, module in list(sys.modules.items()):
            if name.startswith("fluentvibe") and getattr(module, attribute, None) is real:
                monkeypatch.setattr(module, attribute, load)
