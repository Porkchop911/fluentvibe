"""Liquid in wells and tips.

Contents are a list of layers. In a well it runs from the bottom to the surface, in a tip from deep inside to
the orifice, so the end of the list is always what a draw or a dispense reaches first.

Neighbouring layers that share a ``blend`` number are one homogeneous liquid: whatever is taken from it holds a
share of every component. A layer without a number is a single pure reagent.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from typing import TYPE_CHECKING, Optional

if TYPE_CHECKING:
    from .reagent import Reagent

EPSILON_UL = 1e-9


@dataclass
class Layer:
    reagent: "Reagent"
    volume_ul: float
    blend: Optional[int] = None
    bead_free: bool = False
    """Bead buffer drawn while a magnet held the beads back: it brings no beads along."""


def _last_liquid(layers: list[Layer]) -> list[Layer]:
    """The liquid at the end of the list: one pure layer, or all components of one blend."""
    if not layers:
        return []
    number = layers[-1].blend
    if number is None:
        return layers[-1:]
    start = len(layers) - 1
    while start > 0 and layers[start - 1].blend == number:
        start -= 1
    return layers[start:]


def _component(layers: list[Layer], like: Layer) -> Layer | None:
    return next((x for x in layers if x.reagent is like.reagent and x.bead_free == like.bead_free), None)


def draw(layers: list[Layer], volume_ul: float) -> list[Layer]:
    """Take ``volume_ul`` off the end of ``layers`` (or all there is) and return it, first drawn first."""
    drawn: list[Layer] = []
    while volume_ul > EPSILON_UL and layers:
        liquid = _last_liquid(layers)
        available = sum(layer.volume_ul for layer in liquid)
        if available <= volume_ul + EPSILON_UL:
            del layers[-len(liquid):]
            drawn += liquid
            volume_ul -= available
            continue
        share = volume_ul / available
        for layer in liquid:
            taken = volume_ul if len(liquid) == 1 else layer.volume_ul * share
            drawn.append(replace(layer, volume_ul=taken))
            layer.volume_ul -= taken
        break
    return drawn


def unmixed(layers: list[Layer]) -> list[str]:
    """Names of the reagents, surface first, if ``layers`` holds liquids that were never mixed."""
    if len(layers) == len(_last_liquid(layers)):
        return []
    return list(dict.fromkeys(layer.reagent.name for layer in reversed(layers)))


def pour(layers: list[Layer], portion: list[Layer]) -> None:
    """Add ``portion`` at the end of ``layers``. It joins the liquid there if both are the same."""
    for part in portion:
        liquid = _last_liquid(layers)
        same = _component(liquid, part) if liquid and liquid[-1].blend == part.blend else None
        if same is not None:
            same.volume_ul += part.volume_ul
        else:
            layers.append(replace(part))


def mix(layers: list[Layer], number: int) -> None:
    """Turn everything in ``layers`` into one homogeneous liquid, known as blend ``number``."""
    mixed: list[Layer] = []
    for layer in layers:
        same = _component(mixed, layer)
        if same is not None:
            same.volume_ul += layer.volume_ul
        else:
            mixed.append(replace(layer, blend=None))
    if len(mixed) > 1:
        for layer in mixed:
            layer.blend = number
    layers[:] = mixed
