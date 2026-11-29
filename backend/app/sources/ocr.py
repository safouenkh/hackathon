"""Lecture OCR des PDF scannés (migration 0022), en local : Docling + RapidOCR (onnxruntime), aucun service distant.

Règles :
- appelé seulement par scripts.lire_ocr, dans un processus séparé de l'API (un document à la fois) ;
- une langue par lecture (RapidOCR n'en lit qu'une par passage) : français par défaut, arabe sur demande ;
- le texte garde un repère par page (`<!-- page N -->`), lu par le découpage en passages ;
- une page est « à vérifier » si Docling lui donne un score OCR bas, ou si presque rien n'y est lu ;
- le contenu lu est une DONNÉE non fiable : jamais exécuté ni interprété comme une instruction.
"""
from __future__ import annotations

import math
import re
import time
from dataclasses import dataclass, field
from pathlib import Path

# Seuils mesurés à l'étape 0 (29/11/2026, docs/ocr.md) : voir la mesure avant de les changer.
SCORE_MIN = 0.80               # score OCR moyen de la page (confiance des cellules lues), en dessous : à vérifier
CARACTERES_MIN = 40            # lettres et chiffres lus sur la page, en dessous : à vérifier
PAGES_MAX = 200
DELAI_S = 3600.0
LANGUES = {"fr": "latin", "ar": "arabic"}        # code de la lecture -> reconnaisseur PP-OCR de RapidOCR


@dataclass
class LectureOcr:
    texte: str
    pages: int
    pages_a_verifier: list[int] = field(default_factory=list)
    score_moyen: float | None = None
    moteur: str = ""
    duree_s: float = 0.0


def _version_moteur() -> str:
    from importlib.metadata import version
    return f"Docling {version('docling')} + RapidOCR {version('rapidocr')}"


def convertisseur(langue: str, delai_s: float = DELAI_S):
    """Convertisseur Docling (OCR de la page entière : un scan n'a pas de texte numérique)."""
    from docling.datamodel.base_models import InputFormat
    from docling.datamodel.pipeline_options import OcrMode, PdfPipelineOptions, RapidOcrOptions
    from docling.document_converter import DocumentConverter, PdfFormatOption

    opts = PdfPipelineOptions(do_ocr=True, do_table_structure=True, document_timeout=delai_s)
    opts.ocr_options = RapidOcrOptions(lang=[LANGUES[langue]], mode=OcrMode.FULL_PAGE)
    return DocumentConverter(format_options={InputFormat.PDF: PdfFormatOption(pipeline_options=opts)})


def _score(confiance, page_no: int) -> float | None:
    pages = getattr(confiance, "pages", None) or {}
    sc = pages.get(page_no)
    v = getattr(sc, "ocr_score", None) if sc is not None else None
    return float(v) if v is not None and not math.isnan(float(v)) else None


def assembler(textes: dict[int, str], scores: dict[int, float | None]) -> tuple[str, list[int], float | None]:
    """Texte avec repères de page, pages à vérifier, score moyen (pages notées seulement)."""
    morceaux, a_verifier = [], []
    for p in sorted(textes):
        # « <!-- image --> » : marque de Docling pour une image (vu le 29/11 dans les cahiers) ; rien à citer
        t = re.sub(r"\s*<!--\s*image\s*-->\s*", "\n\n", textes[p] or "").strip()
        morceaux.append(f"<!-- page {p} -->\n\n{t}")
        sc = scores.get(p)
        if sum(ch.isalnum() for ch in t) < CARACTERES_MIN or (sc is not None and sc < SCORE_MIN):
            a_verifier.append(p)
    notes = [s for s in scores.values() if s is not None]
    return "\n\n".join(morceaux).strip(), a_verifier, (sum(notes) / len(notes) if notes else None)


def lire(chemin: Path, langue: str = "fr", conv=None, pages_max: int = PAGES_MAX) -> LectureOcr:
    """OCR d'un PDF ; `conv` : convertisseur Docling (ou un faux pour les tests)."""
    if langue not in LANGUES:
        raise ValueError(f"langue_inconnue:{langue}")
    debut = time.perf_counter()
    conv = conv or convertisseur(langue)
    r = conv.convert(str(chemin), page_range=(1, pages_max))
    doc = r.document
    nb = len(getattr(doc, "pages", {}) or {})
    textes = {p: doc.export_to_markdown(page_no=p) for p in range(1, nb + 1)}
    # Docling numérote les scores à partir de 0 ou de 1 selon la version : on prend la clé présente
    base = 0 if 0 in (getattr(r.confidence, "pages", None) or {}) else 1
    scores = {p: _score(r.confidence, p - 1 + base) for p in textes}
    texte, a_verifier, moyen = assembler(textes, scores)
    return LectureOcr(texte=texte, pages=nb, pages_a_verifier=a_verifier, score_moyen=moyen,
                      moteur=_version_moteur(), duree_s=time.perf_counter() - debut)


# ---------- lancement du travail (processus séparé, un seul à la fois) ----------

VERROU_PERIME_S = 6 * 3600


def chemin_verrou() -> Path:
    from app.sources.stockage import dossier_stockage
    return dossier_stockage() / "ocr.verrou"


def en_cours() -> bool:
    v = chemin_verrou()
    return v.exists() and time.time() - v.stat().st_mtime < VERROU_PERIME_S


def lancer(par: str = "espace admin") -> bool:
    """Lance `scripts.lire_ocr` en arrière-plan (il traite toute la file) ; False s'il tourne déjà."""
    import subprocess
    import sys

    from app.sources.stockage import RACINE, dossier_stockage
    if en_cours():
        return False
    journal = dossier_stockage() / "ocr.log"
    journal.parent.mkdir(parents=True, exist_ok=True)
    options: dict = ({"creationflags": subprocess.CREATE_NO_WINDOW} if sys.platform == "win32"
                     else {"start_new_session": True})
    with journal.open("ab") as sortie:
        subprocess.Popen([sys.executable, "-m", "scripts.lire_ocr", "--par", par], cwd=RACINE, stdout=sortie,
                         stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL, **options)
    return True
