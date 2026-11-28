"""Sécurité de l'espace admin : mot de passe (scrypt, bibliothèque standard), jetons de session, limite des
tentatives de connexion. Aucune dépendance nouvelle.

- Le mot de passe n'est jamais stocké : `scrypt$N$r$p$sel$empreinte` (sel aléatoire de 16 octets).
- Le jeton de session (32 octets aléatoires) reste dans le cookie ; la base garde son empreinte SHA-256.
- Après 5 échecs en 5 minutes pour une même adresse ou un même identifiant, la connexion est refusée un moment.
"""
from __future__ import annotations

import hashlib
import hmac
import secrets
import time
from collections import deque
from threading import Lock

_N, _R, _P, _LONGUEUR = 2 ** 15, 8, 1, 64
_MEMOIRE_MAX = 64 * 1024 * 1024        # scrypt N=2^15, r=8 utilise 32 Mo
TENTATIVES_MAX = 5
FENETRE_S = 300.0


def hacher_mot_de_passe(mot_de_passe: str) -> str:
    sel = secrets.token_bytes(16)
    empreinte = hashlib.scrypt(mot_de_passe.encode("utf-8"), salt=sel, n=_N, r=_R, p=_P, dklen=_LONGUEUR,
                               maxmem=_MEMOIRE_MAX)
    return f"scrypt${_N}${_R}${_P}${sel.hex()}${empreinte.hex()}"


# Empreinte factice : une vérification avec un identifiant inconnu coûte le même temps (pas d'énumération).
_FACTICE = hacher_mot_de_passe(secrets.token_hex(16))


def verifier_mot_de_passe(mot_de_passe: str, stocke: str | None) -> bool:
    try:
        _, n, r, p, sel, attendu = (stocke or _FACTICE).split("$")
        calcule = hashlib.scrypt(mot_de_passe.encode("utf-8"), salt=bytes.fromhex(sel), n=int(n), r=int(r),
                                 p=int(p), dklen=len(attendu) // 2, maxmem=_MEMOIRE_MAX)
    except (ValueError, TypeError):
        return False
    return stocke is not None and hmac.compare_digest(calcule.hex(), attendu)


def nouveau_jeton() -> str:
    return secrets.token_urlsafe(32)


def empreinte_jeton(jeton: str) -> str:
    return hashlib.sha256(jeton.encode("ascii", errors="ignore")).hexdigest()


class LimiteTentatives:
    """Échecs récents par clé (adresse IP, identifiant). En mémoire : une seule instance du backend."""

    def __init__(self, maximum: int = TENTATIVES_MAX, fenetre_s: float = FENETRE_S, horloge=time.monotonic):
        self.maximum, self.fenetre_s, self.horloge = maximum, fenetre_s, horloge
        self._echecs: dict[str, deque[float]] = {}
        self._verrou = Lock()

    def _recents(self, cle: str) -> deque[float]:
        q = self._echecs.setdefault(cle, deque())
        limite = self.horloge() - self.fenetre_s
        while q and q[0] < limite:
            q.popleft()
        return q

    def bloque(self, *cles: str) -> bool:
        with self._verrou:
            return any(len(self._recents(c)) >= self.maximum for c in cles)

    def echec(self, *cles: str) -> None:
        with self._verrou:
            for c in cles:
                self._recents(c).append(self.horloge())
            if len(self._echecs) > 10_000:          # borne la mémoire
                for c in [c for c, q in self._echecs.items() if not q][:5_000]:
                    del self._echecs[c]

    def reussite(self, *cles: str) -> None:
        with self._verrou:
            for c in cles:
                self._echecs.pop(c, None)
