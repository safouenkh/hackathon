"""Dossier de stockage des fichiers de l'application : copie des fichiers déjà importés et enregistrement en base.

Disposition (dossier STOCKAGE_DIR, hors Git, à sauvegarder avec la base) :
    documents/<id du document>/v<rang de la version>/<nom d'origine>
    non_rattaches/<chemin d'origine>                      fichiers sans document, gardés et listés

Règles : on COPIE, les fichiers d'origine ne sont ni déplacés ni modifiés ; l'empreinte SHA-256 est
vérifiée après chaque copie ; un fichier déjà rangé avec un contenu différent n'est jamais écrasé ;
quand la base connaît l'empreinte d'origine (services, formulaires, pages AFI, texte des cahiers,
réponses brutes des organismes), elle doit correspondre, sinon rien n'est écrit.
"""
from __future__ import annotations

import hashlib
import json
import mimetypes
import shutil
from dataclasses import dataclass, field
from pathlib import Path

import psycopg

from app.config import get_settings
from app.sources.organismes import lire_md

RACINE = Path(__file__).resolve().parents[3]
AUTEUR = "Rangement initial des fichiers (scripts.ranger_fichiers)"
_TYPES = {".md": "text/markdown", ".json": "application/json", ".pdf": "application/pdf", ".html": "text/html"}


def dossier_stockage() -> Path:
    d = get_settings().stockage_dir
    return Path(d) if d else RACINE / "stockage"


def sha256_fichier(chemin: Path) -> str:
    h = hashlib.sha256()
    with chemin.open("rb") as f:
        for bloc in iter(lambda: f.read(1 << 20), b""):
            h.update(bloc)
    return h.hexdigest()


def type_media(chemin: Path) -> str:
    return _TYPES.get(chemin.suffix.lower()) or mimetypes.guess_type(chemin.name)[0] or "application/octet-stream"


@dataclass(frozen=True)
class Element:
    source: Path
    chemin: str                       # relatif au dossier de stockage, séparateur « / »
    document_id: int | None
    version_id: int | None
    role: str                         # original | texte | annexe


@dataclass(frozen=True)
class Emplacements:
    """Dossiers d'où viennent les fichiers déjà importés (entrées de l'import, modifiables en option)."""
    projet: Path = RACINE
    paquet: Path = RACINE / "afi_graphrag_package" / "afi_graphrag_package"
    cahiers_pdf: Path = RACINE / "Chatbot Dalila" / "Dalila use case 1" / "cahier_charges"
    organismes: Path = RACINE / "sources-organismes"
    services: Path = RACINE / "afi-services-markdown"


@dataclass
class Rapport:
    appliquer: bool
    erreurs: list[str] = field(default_factory=list)
    avertissements: list[str] = field(default_factory=list)
    copies: list[str] = field(default_factory=list)
    inchanges: list[str] = field(default_factory=list)
    octets: int = 0

    @property
    def ok(self) -> bool:
        return not self.erreurs


def planifier(versions: list[dict], e: Emplacements, r: Rapport) -> list[Element]:
    """Versions de la base (id, document_id, type, sha256, original_path, url, rang) -> fichiers à ranger."""
    manifeste_org = e.organismes / "manifeste.json"
    manifeste = json.loads(manifeste_org.read_text(encoding="utf-8")) if manifeste_org.is_file() else {}
    pdfs = {p.stem: p for p in e.cahiers_pdf.glob("*.pdf")} if e.cahiers_pdf.is_dir() else {}
    elements: list[Element] = []
    pris: set[Path] = set()

    def ajouter(v: dict | None, source: Path, role: str, sha_attendu: str | None = None) -> bool:
        if not source.is_file():
            r.erreurs.append(f"fichier absent : {source}")
            return False
        if sha_attendu and sha256_fichier(source) != sha_attendu:
            r.erreurs.append(f"empreinte différente de celle notée à l'import : {source}")
            return False
        if v is None:
            chemin = f"non_rattaches/{source.relative_to(e.projet).as_posix()}"
        else:
            chemin = f"documents/{v['document_id']}/v{v['rang']}/{source.name}"
        elements.append(Element(source, chemin, v and v["document_id"], v and v["version_id"], role))
        pris.add(source.resolve())
        return True

    for v in versions:
        type_, origine = v["type"], v["original_path"]
        if type_ in ("cahier_charges", "donnees_zones"):
            # chemin noté relatif au parent du paquet importé : on le rattache au dossier du paquet
            source = e.paquet / Path(*Path(origine).parts[1:])
            if ajouter(v, source, "texte" if type_ == "cahier_charges" else "original", v["sha256"]) \
                    and type_ == "cahier_charges":
                pdf = pdfs.get(source.stem) or pdfs.get(f"{source.stem}-compressed")
                if pdf is None:
                    r.avertissements.append(f"pas de PDF pour {source.name}")
                else:
                    ajouter(v, pdf, "original")
        elif type_ == "page_organisme":
            source = e.projet / origine
            if not source.is_file():
                r.erreurs.append(f"fichier absent : {source}")
                continue
            texte = lire_md(source)[1]
            if hashlib.sha256(texte.encode("utf-8")).hexdigest() != v["sha256"]:
                r.avertissements.append(f"document {v['document_id']} v{v['rang']} : ancienne version, son fichier a "
                                        "été remplacé depuis ; son texte reste en base")
                continue
            ajouter(v, source, "texte")
            m = manifeste.get(v["url"] or "", {})
            if m.get("fichier"):
                ajouter(v, e.organismes / m["fichier"], "original", m.get("sha256"))
            else:
                r.avertissements.append(f"{v['url']} : réponse brute non notée au manifeste")
        else:                                           # services, formulaires, pages AFI
            source = e.projet / origine
            if ajouter(v, source, "original", v["sha256"]):
                note = source.parent / "originaux" / "STATUT.md"
                if note.is_file():
                    ajouter(v, note, "annexe")

    # Rien n'est ignoré : tout autre fichier des dossiers sources est gardé, sans document.
    for dossier in (e.services / "data" / "documents", e.organismes / "brut", e.organismes / "md", e.cahiers_pdf):
        if dossier.is_dir():
            for f in sorted(p for p in dossier.rglob("*") if p.is_file()):
                if f.resolve() not in pris:
                    ajouter(None, f, "annexe")
    return elements


def copier(element: Element, stockage: Path, appliquer: bool) -> tuple[str, int, bool]:
    """(sha256, taille, copié maintenant ?). Refuse d'écraser un fichier différent déjà rangé."""
    sha = sha256_fichier(element.source)
    cible = stockage / element.chemin
    if cible.exists():
        if sha256_fichier(cible) != sha:
            raise ValueError(f"déjà rangé avec un autre contenu : {element.chemin}")
        return sha, element.source.stat().st_size, False
    if appliquer:
        cible.parent.mkdir(parents=True, exist_ok=True)
        provisoire = cible.with_name(cible.name + ".partiel")
        shutil.copyfile(element.source, provisoire)
        if sha256_fichier(provisoire) != sha:
            provisoire.unlink()
            raise OSError(f"copie différente de l'original : {element.chemin}")
        provisoire.replace(cible)
    return sha, element.source.stat().st_size, True


_VERSIONS = """
SELECT v.id, v.document_id, d.type, v.sha256, v.original_path, so.url,
       (SELECT count(*) FROM assistant.document_versions x WHERE x.document_id = v.document_id AND x.id <= v.id)
FROM assistant.document_versions v
JOIN assistant.documents d ON d.id = v.document_id
JOIN assistant.sources so ON so.id = d.source_id
WHERE v.original_path IS NOT NULL ORDER BY v.document_id, v.id LIMIT 20000
"""


def ranger(conninfo: str, stockage: Path | None = None, emplacements: Emplacements | None = None,
           appliquer: bool = False) -> Rapport:
    """Contrôle (rien n'est écrit) ou rangement réel avec `appliquer=True`. Relançable sans doublon."""
    stockage, e, r = stockage or dossier_stockage(), emplacements or Emplacements(), Rapport(appliquer=appliquer)
    with psycopg.connect(conninfo) as conn:
        versions = [dict(zip(("version_id", "document_id", "type", "sha256", "original_path", "url", "rang"), l))
                    for l in conn.execute(_VERSIONS).fetchall()]
        elements = planifier(versions, e, r)
        if r.erreurs:
            return r
        deja = dict(conn.execute("SELECT chemin, sha256 FROM assistant.fichiers LIMIT 100000").fetchall())
        for el in elements:
            try:
                sha, taille, copie = copier(el, stockage, appliquer)
            except (OSError, ValueError) as exc:
                r.erreurs.append(str(exc))
                continue
            if el.chemin in deja:
                if deja[el.chemin] != sha:
                    r.erreurs.append(f"empreinte en base différente : {el.chemin}")
                elif copie:                      # noté en base mais le fichier manquait : remis en place
                    r.copies.append(el.chemin)
                    r.octets += taille
                else:
                    r.inchanges.append(el.chemin)
                continue
            r.copies.append(el.chemin)
            r.octets += taille
            if appliquer:
                importe = el.source.relative_to(e.projet).as_posix() if el.source.is_relative_to(e.projet) else str(el.source)
                conn.execute(
                    "INSERT INTO assistant.fichiers (document_id, version_id, role, chemin, nom_origine, media_type, "
                    "taille, sha256, importe_de, ajoute_par) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)",
                    (el.document_id, el.version_id, el.role, el.chemin, el.source.name, type_media(el.source), taille,
                     sha, importe, AUTEUR))
    return r
