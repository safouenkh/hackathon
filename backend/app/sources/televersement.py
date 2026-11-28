"""Fichiers déposés depuis l'espace admin : contrôle du contenu, nom sûr, lecture du texte.

Règles :
- le type est vérifié sur le CONTENU (signature), pas seulement sur l'extension annoncée ;
- le texte est lu seulement pour les PDF ayant du texte, le Markdown et le texte brut. PDF scannés, Word, Excel
  et images : le fichier est gardé, sans texte (lecture prévue en phase 7) — Dalila ne le cite donc pas ;
- le contenu d'un document est une donnée non fiable : il n'est jamais exécuté ni interprété comme instruction.
"""
from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from pathlib import Path

TAILLE_MAX = 60 * 1024 * 1024           # les cahiers des charges scannés font 15 à 50 Mo
PAGES_MAX = 1500
TEXTE_MAX = 3_000_000                   # caractères gardés au plus
_MIN_TEXTE_UTILE = 120                  # en dessous : PDF considéré comme scanné (aucun texte exploitable)

# extension -> (type de média, signatures acceptées au début du fichier ; vide = texte UTF-8)
FORMATS: dict[str, tuple[str, tuple[bytes, ...]]] = {
    ".pdf": ("application/pdf", (b"%PDF-",)),
    ".md": ("text/markdown", ()),
    ".txt": ("text/plain", ()),
    ".docx": ("application/vnd.openxmlformats-officedocument.wordprocessingml.document", (b"PK\x03\x04",)),
    ".xlsx": ("application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", (b"PK\x03\x04",)),
    ".png": ("image/png", (b"\x89PNG\r\n\x1a\n",)),
    ".jpg": ("image/jpeg", (b"\xff\xd8\xff",)),
    ".jpeg": ("image/jpeg", (b"\xff\xd8\xff",)),
}


class FichierRefuse(ValueError):
    """Le code (premier argument) est renvoyé tel quel à la page admin."""


def nom_sur(nom: str) -> str:
    """Nom de fichier sans chemin ni caractère spécial (garde lettres accentuées, chiffres, - _ . espace)."""
    base = unicodedata.normalize("NFC", Path(nom.replace("\\", "/")).name).strip()
    base = re.sub(r"[^\w.\- ]+", "_", base).strip(" .")
    base = re.sub(r"\.{2,}", ".", base)
    if not base or "." not in base:
        raise FichierRefuse("nom_de_fichier_invalide")
    racine, ext = base.rsplit(".", 1)
    return f"{racine[:100]}.{ext.lower()}"


def format_du_fichier(nom: str, debut: bytes) -> str:
    """Type de média vérifié sur le contenu ; FichierRefuse si l'extension est inconnue ou ne correspond pas."""
    ext = Path(nom).suffix.lower()
    if ext not in FORMATS:
        raise FichierRefuse("format_non_accepte")
    media, signatures = FORMATS[ext]
    if signatures:
        if not any(debut.startswith(s) for s in signatures):
            raise FichierRefuse("contenu_ne_correspond_pas")
    elif b"\x00" in debut:
        raise FichierRefuse("contenu_ne_correspond_pas")
    return media


@dataclass(frozen=True)
class Texte:
    texte: str | None
    raison: str | None                  # pourquoi il n'y a pas de texte (None s'il y en a)
    pages: int | None = None


def _pdf(chemin: Path) -> Texte:
    from pypdf import PdfReader
    from pypdf.errors import PdfReadError

    try:
        lecteur = PdfReader(str(chemin))
        if lecteur.is_encrypted:
            return Texte(None, "pdf_protege")
        n = len(lecteur.pages)
        if n > PAGES_MAX:
            return Texte(None, "pdf_trop_de_pages", n)
        morceaux, total = [], 0
        for i, page in enumerate(lecteur.pages, start=1):
            t = (page.extract_text() or "").strip()
            if t:
                morceaux.append(f"<!-- page {i} -->\n\n{t}")      # repère lu par le découpage (numéro de page)
                total += len(t)
            if total > TEXTE_MAX:
                break
    except (PdfReadError, ValueError, KeyError, TypeError, RecursionError):
        return Texte(None, "pdf_illisible")
    texte = "\n\n".join(morceaux)[:TEXTE_MAX]
    if sum(ch.isalnum() for ch in texte) < _MIN_TEXTE_UTILE:
        return Texte(None, "pdf_sans_texte", n)                   # scanné : OCR prévu en phase 7
    return Texte(texte, None, n)


def lire_texte(chemin: Path, media_type: str) -> Texte:
    if media_type == "application/pdf":
        return _pdf(chemin)
    if media_type in ("text/markdown", "text/plain"):
        try:
            texte = chemin.read_text(encoding="utf-8-sig")[:TEXTE_MAX]
        except UnicodeDecodeError:
            return Texte(None, "texte_non_utf8")
        return Texte(texte, None) if texte.strip() else Texte(None, "fichier_vide")
    return Texte(None, "format_lu_en_phase_7")
