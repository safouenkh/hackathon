"""Action sur la carte interactive du site (demande du 29/11) : quand le promoteur demande des lots précis, la carte
affichée à côté de la conversation se place sur leur zone et montre ces lots.

L'action se déduit des outils RÉELLEMENT appelés pendant le tour (details_lot, comparer_lots, chercher_lots,
details_zone) : jamais du texte du modèle, donc jamais un lot ou une zone inventés, et aucun appel au modèle en plus.
Seules les zones visibles sur la carte publique (`zones.zone_show`) sont montrées : la carte du site n'affiche pas
les autres.
"""
from __future__ import annotations

from typing import Any

MAX_LOTS = 10


def _zones_publiques() -> set[int]:
    from app.repositories import afi as repo_afi
    return {z["code_zone"] for z in repo_afi.zones() if z.get("zone_show")}


def _depuis_lots(lots: list[dict], focus: int | None = None) -> dict | None:
    """Zone du premier lot (ou du lot `focus`) et les lots de cette zone."""
    lots = [l for l in lots if isinstance(l, dict) and isinstance(l.get("lot_id"), int) and isinstance(l.get("zone_id"), int)]
    if not lots:
        return None
    tete = next((l for l in lots if l["lot_id"] == focus), lots[0])
    meme_zone = [l["lot_id"] for l in lots if l["zone_id"] == tete["zone_id"]][:MAX_LOTS]
    return {"zone_id": tete["zone_id"], "lot_ids": meme_zone, "focus": tete["lot_id"]}


def action_carte(appels: list[dict[str, Any]], publiques: set[int] | None = None) -> dict | None:
    """{zone_id, lot_ids, focus} d'après le DERNIER outil du tour qui désigne un lot ou une zone ; None sinon."""
    action = None
    for a in reversed(appels or []):
        if a.get("erreur"):
            continue
        d = (a.get("resultat") or {}).get("donnees") or {}
        nom = a.get("outil")
        if nom == "details_lot" and d.get("lot"):
            action = _depuis_lots([d["lot"]])
        elif nom == "comparer_lots":
            action = _depuis_lots([x.get("lot") for x in d.get("lignes") or []])
        elif nom == "chercher_lots":
            action = _depuis_lots(d.get("lots") or [])
        elif nom == "details_zone" and isinstance((d.get("zone") or {}).get("zone_id"), int):
            action = {"zone_id": d["zone"]["zone_id"], "lot_ids": [], "focus": None}
        if action:
            break
    if not action:
        return None
    if action["zone_id"] not in (publiques if publiques is not None else _zones_publiques()):
        return None
    return action
