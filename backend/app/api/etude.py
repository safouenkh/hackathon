"""Page de l'étude de projet (/etude), remise à la fin de l'entretien guidé : HTML imprimable (« Enregistrer en PDF »).

Tout le texte variable est échappé (html.escape) AVANT la mise en forme des extraits (tableaux et listes Markdown
des sources : seules des balises fixes sont ajoutées) ; aucune ressource externe ; un seul petit script (bouton
Imprimer) autorisé par un nonce. Le lien ne porte que les réponses de l'entretien (r.<code>=valeur), jamais d'identité.
Pas de `from __future__ import annotations` : FastAPI lit les types réels des paramètres.
"""
import re
import secrets
from datetime import date
from html import escape

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse

from app.processing.etude import Element, Etude, Section, construire
from app.processing.schemas import DATE_INSTANTANE_AFI

router = APIRouter(tags=["etude"])
_CODE = re.compile(r"^[a-z][a-z0-9_]{1,29}$")
MAX_LIGNES_TABLEAU = 6
MAX_ELEMENTS_LISTE = 8
MAX_BLOCS = 6

# Textes de l'interface de la page (pas des données AFI). Avertissements : phrases simples, montrées seulement quand
# elles changent quelque chose pour l'investisseur (voir _avertissements) ; les autres codes restent internes.
TEXTES = {
    "fr": {"titre": "Étude de votre projet", "sous": "Préparée par Dalila, l'assistante de l'AFI, le {j}, à partir de vos réponses et des sources citées.",
           "imprimer": "Imprimer / enregistrer en PDF", "en_bref": "En bref", "votre_projet": "Votre projet",
           "contacter": "À contacter en premier", "projet": "Vos réponses", "organismes": "Organismes et avantages",
           "accompagnement": "Accompagnement", "terrains": "Terrains de l'AFI", "demarches": "Démarches hors AFI",
           "source": "Source", "a_verifier": "à vérifier auprès de l'organisme", "non_precise": "Non précisé",
           "pour": "Pour : {p}", "lu_le": "lu le {d}",
           "diplome_cite": "La source parle des diplômés : « {p} ». Vérifiez la condition qui s'applique à vous.",
           "indisponible": "Cette information n'a pas pu être lue pour le moment.",
           "aucune_source": "Les sources consultées ne citent pas d'accompagnement pour ce profil : contactez l'APII (industrie, services) ou l'APIA (agriculture, pêche).",
           "aucun_lot": "Aucun lot ne correspond à tous ces critères dans les données de l'AFI.",
           "criteres": "Critères appliqués", "rayon": "rayon de {r} km autour de l'équipement choisi",
           "lots_trouves": "{n} lot(s) correspondent ; les premiers sont listés.",
           "suite": "Prochaines étapes", "a_savoir": "À savoir",
           "extraits": "Les extraits sont recopiés automatiquement des sites officiels des organismes, et choisis parce qu'ils sont proches de votre projet : ils peuvent ne pas répondre exactement. Vérifiez-les sur le lien « Source ».",
           "etapes": ["Contactez les organismes cités pour confirmer les avantages et l'accompagnement qui s'appliquent à votre projet.",
                      "Pour un terrain : demandez à Dalila de préparer la demande d'acquisition, puis confirmez la disponibilité auprès de l'AFI.",
                      "Pour chaque démarche citée : vérifiez la fiche officielle (lien) avant de constituer le dossier."],
           "limites": "Étude générée automatiquement : seuls les faits des sources citées y figurent. Les prix et les disponibilités des lots viennent d'un instantané des données de l'AFI du {d} : ils sont indicatifs et à reconfirmer. Ce document n'engage pas l'AFI.",
           "avert": {"nationalite_a_preciser": "Investisseur étranger : des règles particulières s'appliquent. Précisez-le à l'organisme.",
                     "montant_a_preciser": "L'organisme qui traite votre dossier dépend du coût total du projet : indiquez ce coût quand vous le contactez.",
                     "secteur_a_preciser": "Le secteur n'est pas précisé : les organismes cités sont généraux.",
                     "gouvernorat_non_reconnu": "Le gouvernorat n'a pas été reconnu : les résultats ne sont pas filtrés par région.",
                     "donnee_non_fraiche": "Informations datées : vérifiez-les sur le lien officiel.",
                     "activite_non_filtree": "La compatibilité de l'activité avec la zone n'est pas vérifiée (voir son cahier des charges).",
                     "prix_indicatif": "Prix indicatifs (instantané), pas des prix actuels.",
                     "source_indisponible": "Une source n'était pas disponible."}},
    "ar": {"titre": "دراسة مشروعك", "sous": "أعدّتها دليلة، مساعدة الوكالة العقارية الصناعية، بتاريخ {j}، انطلاقاً من إجاباتك والمصادر المذكورة.",
           "imprimer": "طباعة / حفظ بصيغة PDF", "en_bref": "باختصار", "votre_projet": "مشروعك",
           "contacter": "الهيكل الذي تتصل به أولاً", "projet": "إجاباتك", "organismes": "الهياكل والامتيازات",
           "accompagnement": "المرافقة", "terrains": "مقاسم الوكالة", "demarches": "إجراءات خارج الوكالة",
           "source": "المصدر", "a_verifier": "يجب التثبت منه لدى الهيكل المعني", "non_precise": "غير محدد",
           "pour": "بخصوص: {p}", "lu_le": "قُرئ في {d}",
           "diplome_cite": "المصدر يتحدث عن حاملي الشهادات: «{p}». تثبّت من الشرط الذي ينطبق عليك.",
           "indisponible": "تعذّرت قراءة هذه المعلومة حالياً.",
           "aucune_source": "المصادر المعتمدة لا تذكر مرافقة لهذا الوضع: اتصل بوكالة النهوض بالصناعة والتجديد (الصناعة والخدمات) أو وكالة النهوض بالاستثمارات الفلاحية (الفلاحة والصيد البحري).",
           "aucun_lot": "لا يوجد مقسم يستجيب لكل هذه المعايير في بيانات الوكالة.",
           "criteres": "المعايير المطبقة", "rayon": "في دائرة {r} كم حول التجهيز المختار",
           "lots_trouves": "{n} مقسم(ات) تستجيب؛ هذه الأولى منها.",
           "suite": "الخطوات القادمة", "a_savoir": "للعلم",
           "extraits": "المقتطفات منقولة آلياً من المواقع الرسمية للهياكل، واختيرت لأنها الأقرب إلى مشروعك: قد لا تجيب بدقة. تثبّت منها عبر رابط «المصدر».",
           "etapes": ["اتصل بالهياكل المذكورة للتأكد من الامتيازات والمرافقة التي تنطبق على مشروعك.",
                      "بالنسبة للمقسم: اطلب من دليلة إعداد مطلب الاقتناء، ثم تأكد من توفره لدى الوكالة.",
                      "لكل إجراء مذكور: راجع البطاقة الرسمية (الرابط) قبل إعداد الملف."],
           "limites": "دراسة مُعدّة آلياً: لا تتضمن إلا ما ورد في المصادر المذكورة. أسعار المقاسم وتوفرها مأخوذة من نسخة من بيانات الوكالة بتاريخ {d}: هي استرشادية ويجب التأكد منها. هذه الوثيقة لا تُلزم الوكالة.",
           "avert": {"nationalite_a_preciser": "مستثمر أجنبي: تنطبق قواعد خاصة. أعلم الهيكل المعني بذلك.",
                     "montant_a_preciser": "الهيكل الذي يدرس ملفك يتغير حسب الكلفة الجملية للمشروع: اذكرها عند الاتصال به.",
                     "secteur_a_preciser": "القطاع غير محدد: الهياكل المذكورة عامة.",
                     "gouvernorat_non_reconnu": "لم يتم التعرف على الولاية: النتائج غير مصفاة حسب الجهة.",
                     "donnee_non_fraiche": "معلومات مؤرخة: تثبّت منها عبر الرابط الرسمي.",
                     "activite_non_filtree": "توافق النشاط مع المنطقة غير مُتحقق منه (راجع كراس الشروط).",
                     "prix_indicatif": "أسعار استرشادية (نسخة قديمة)، وليست أسعاراً حالية.",
                     "source_indisponible": "أحد المصادر لم يكن متاحاً."}},
    "en": {"titre": "Your project study", "sous": "Prepared by Dalila, the AFI assistant, on {j}, from your answers and the sources cited.",
           "imprimer": "Print / save as PDF", "en_bref": "In short", "votre_projet": "Your project",
           "contacter": "Contact first", "projet": "Your answers", "organismes": "Agencies and incentives",
           "accompagnement": "Support", "terrains": "AFI land", "demarches": "Procedures outside AFI",
           "source": "Source", "a_verifier": "to be checked with the agency", "non_precise": "Not specified",
           "pour": "For: {p}", "lu_le": "read on {d}",
           "diplome_cite": "The source mentions graduates: “{p}”. Check which condition applies to you.",
           "indisponible": "This information could not be read at the moment.",
           "aucune_source": "The sources consulted cite no support for this profile: contact APII (industry, services) or APIA (agriculture, fishing).",
           "aucun_lot": "No plot matches all these criteria in AFI data.",
           "criteres": "Criteria applied", "rayon": "within {r} km of the chosen facility",
           "lots_trouves": "{n} plot(s) match; the first ones are listed.",
           "suite": "Next steps", "a_savoir": "Good to know",
           "extraits": "Excerpts are copied automatically from the agencies' official websites and chosen because they are close to your project: they may not answer exactly. Check them on the “Source” link.",
           "etapes": ["Contact the agencies cited to confirm which incentives and support apply to your project.",
                      "For land: ask Dalila to prepare the acquisition application, then confirm availability with AFI.",
                      "For each procedure cited: check the official sheet (link) before building the file."],
           "limites": "Automatically generated study: only facts from the cited sources appear. Plot prices and availability come from a snapshot of AFI data dated {d}: they are indicative and must be reconfirmed. This document does not bind AFI.",
           "avert": {"nationalite_a_preciser": "Foreign investor: specific rules apply. Tell the agency.",
                     "montant_a_preciser": "Which agency handles your file depends on the total project cost: give it when you contact them.",
                     "secteur_a_preciser": "The sector is not specified: the agencies cited are general.",
                     "gouvernorat_non_reconnu": "The governorate was not recognised: results are not filtered by region.",
                     "donnee_non_fraiche": "Dated information: check it on the official link.",
                     "activite_non_filtree": "Whether the activity is allowed in the zone is not checked (see its specifications).",
                     "prix_indicatif": "Indicative prices (snapshot), not current prices.",
                     "source_indisponible": "A source was not available."}},
}

STYLE = """
:root{--afi:#0b4965;--encre:#132e42;--gris:#4e626f;--trait:#d6e1e4;--fond:#f4f8f9}
*{box-sizing:border-box}
body{font:15px/1.55 system-ui,-apple-system,"Segoe UI",Roboto,Arial,sans-serif;color:var(--encre);max-width:880px;margin:0 auto;padding:0 20px 32px;background:#fff}
header{background:var(--afi);color:#fff;margin:0 -20px 1.2rem;padding:20px 20px 16px;display:flex;gap:1rem;align-items:flex-end;justify-content:space-between;flex-wrap:wrap}
header h1{font-size:1.55rem;margin:0 0 .2rem}header p{margin:0;opacity:.9;font-size:.9rem;max-width:36rem}
button{font:inherit;font-weight:700;border:2px solid #fff;border-radius:8px;background:#fff;color:var(--afi);padding:.5rem 1rem;cursor:pointer}
button:focus-visible{outline:3px solid #ffd166;outline-offset:2px}
h2{font-size:1.15rem;margin:1.8rem 0 .7rem;padding-bottom:.3rem;border-bottom:2px solid var(--afi);color:var(--afi)}
.bref{background:var(--fond);border:1px solid var(--trait);border-radius:10px;padding:.9rem 1.1rem}
.bref h2{margin:0 0 .5rem;border:0;padding:0}.bref p{margin:.3rem 0}.bref b{color:var(--gris);font-weight:600}
dl{display:grid;grid-template-columns:minmax(10rem,40%) 1fr;gap:.35rem 1rem;margin:0}dt{color:var(--gris)}dd{margin:0;font-weight:600}
dd.vide{font-weight:400;color:var(--gris);font-style:italic}
.carte{border:1px solid var(--trait);border-radius:10px;padding:.8rem 1rem;margin:.7rem 0;break-inside:avoid}
.carte h3{font-size:1rem;margin:0 0 .15rem}.tete{display:flex;gap:.6rem;align-items:baseline;flex-wrap:wrap}
.org{display:inline-block;background:var(--afi);color:#fff;border-radius:4px;padding:0 .4rem;font-size:.75rem;font-weight:700;letter-spacing:.02em}
.pour{display:inline-block;background:#e6f0f3;color:var(--afi);border-radius:4px;padding:0 .4rem;font-size:.75rem;font-weight:600}
.meta{font-size:.8rem;color:var(--gris);margin-top:.35rem}
.ext{font-size:.9rem;margin-top:.5rem}.ext h4{font-size:.88rem;margin:.6rem 0 .2rem;color:var(--gris)}
.ext p{margin:.3rem 0}.ext ul{margin:.3rem 0;padding-inline-start:1.2rem}.ext li{margin:.15rem 0}
.tab{overflow-x:auto}table{border-collapse:collapse;width:100%;font-size:.8rem;margin:.4rem 0}
th,td{border:1px solid var(--trait);padding:.3rem .4rem;text-align:start;vertical-align:top}th{background:var(--fond)}
.av{background:#fff8e6;border-inline-start:4px solid #b7791f;padding:.45rem .8rem;margin:.6rem 0;font-size:.88rem;border-radius:0 6px 6px 0;break-inside:avoid}
.av ul{margin:0;padding-inline-start:1.1rem}.note{font-size:.88rem;color:var(--gris)}
.cond{font-size:.82rem;color:#7a4b00;margin-top:.35rem}
a{color:var(--afi);overflow-wrap:anywhere}ol li{margin:.35rem 0}
.limites{margin-top:2rem;font-size:.8rem;color:var(--gris);border-top:1px solid var(--trait);padding-top:.6rem}
@page{size:A4;margin:14mm}
@media print{body{max-width:none;padding:0;font-size:11pt}header{margin:0 0 1rem;-webkit-print-color-adjust:exact;print-color-adjust:exact}
button{display:none}a{color:var(--encre)}.src::after{content:" (" attr(href) ")";font-size:.75rem;color:var(--gris)}
h2{break-after:avoid}.org,.pour,th,.av{-webkit-print-color-adjust:exact;print-color-adjust:exact}}
"""


def _e(x) -> str:
    return escape(str(x)) if x is not None else ""


def _gras(s: str) -> str:
    """**texte** -> <strong> (sur un texte déjà échappé)."""
    return re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", s).replace("**", "")


def _cellules(ligne: str) -> list[str]:
    return [c.strip() for c in ligne.strip().strip("|").split("|")]


def extrait_html(texte: str) -> str:
    """Extrait d'une source (Markdown : tableaux, listes, paragraphes) -> HTML. Le texte est échappé d'abord : seules
    des balises fixes sont ajoutées. Longueur bornée par lignes de tableau, éléments de liste et blocs."""
    t = escape(texte or "")
    blocs, coupe = [], False
    for bloc in [b for b in re.split(r"\n\s*\n", t) if b.strip()]:
        if len(blocs) >= MAX_BLOCS:
            coupe = True
            break
        lignes = [l for l in bloc.splitlines() if l.strip()]
        if all(l.lstrip().startswith("|") for l in lignes):
            rangs = [_cellules(l) for l in lignes if not re.fullmatch(r"[\s|:\-]+", l)]
            tete, corps = rangs[0], rangs[1:]
            if len(corps) > MAX_LIGNES_TABLEAU:
                corps, coupe = corps[:MAX_LIGNES_TABLEAU], True
            h = "".join(f"<th>{_gras(c)}</th>" for c in tete)
            b = "".join("<tr>" + "".join(f"<td>{_gras(c)}</td>" for c in r) + "</tr>" for r in corps)
            blocs.append(f"<div class=tab><table><thead><tr>{h}</tr></thead><tbody>{b}</tbody></table></div>")
            continue
        html, liste = [], []

        def fermer():
            nonlocal liste
            if liste:
                html.append("<ul>" + "".join(f"<li>{x}</li>" for x in liste) + "</ul>")
                liste = []
        texte_p = []
        for l in lignes:
            m = re.match(r"^\s*[-*•]\s+(.*)$", l)
            if m:
                if texte_p:
                    html.append("<p>" + "<br>".join(texte_p) + "</p>")
                    texte_p = []
                if len(liste) < MAX_ELEMENTS_LISTE:
                    liste.append(_gras(m.group(1)))
                else:
                    coupe = True
            else:
                fermer()
                texte_p.append(_gras(l.strip()))
        fermer()
        if texte_p:
            html.append("<p>" + "<br>".join(texte_p) + "</p>")
        blocs.append("".join(html))
    return "".join(blocs) + ("<p>…</p>" if coupe else "")


def _date(d: str) -> str:
    """2026-11-27 -> 27/11/2026 (autre format : tel quel)."""
    m = re.fullmatch(r"(\d{4})-(\d{2})-(\d{2})", d or "")
    return f"{m[3]}/{m[2]}/{m[1]}" if m else d


def _lien(url: str | None, t: dict) -> str:
    if url and re.match(r"^https?://", url):
        return f'<a class=src href="{_e(url)}" rel="noopener noreferrer">{_e(t["source"])}</a>'
    return ""


def _carte(x: Element, t: dict) -> str:
    tete = (f"<span class=org>{_e(x.organisme)}</span>" if x.organisme and x.organisme != x.titre else "")
    tete += f"<h3>{_e(x.titre)}</h3>" + (f"<span class=pour>{_e(t['pour'].format(p=x.pour))}</span>" if x.pour else "")
    corps = ""
    for sous, texte in x.extraits:
        corps += (f"<h4>{_e(sous)}</h4>" if sous else "") + extrait_html(texte)
    if x.texte and not x.extraits:
        corps += f"<p>{_e(x.texte)}</p>"
    meta = " · ".join(v for v in (t["lu_le"].format(d=_date(x.date)) if x.date else None,
                                   t["a_verifier"] if x.a_verifier else None) if v)
    lien = _lien(x.url, t)
    pied = " · ".join(v for v in (lien, _e(meta)) if v)
    return (f"<article class=carte><div class=tete>{tete}</div>"
            + (f"<div class=ext>{corps}</div>" if corps else "")
            + (f"<p class=cond>{_e(t['diplome_cite'].format(p=x.diplome))}</p>" if x.diplome else "")
            + (f"<div class=meta>{pied}</div>" if pied else "") + "</article>")


def _avertissements(codes: list[str], r: dict) -> list[str]:
    """Codes montrés à l'investisseur, seulement s'ils changent quelque chose pour lui (les autres restent internes,
    ex. regime_ancien : textes de l'ancien code déjà écartés par l'outil)."""
    garder = []
    for c in codes:
        if c == "nationalite_a_preciser" and not (r.get("investisseur_etranger") == "oui"
                                                  or r.get("profil") == "groupe_etranger"):
            continue
        if c == "montant_a_preciser" and r.get("investissement_dt"):
            continue
        garder.append(c)
    return garder


def _section(s: Section, t: dict, r: dict, dits: set) -> str:
    h = [f"<section><h2>{_e(t[s.code])}</h2>"]
    if s.indisponible:
        h.append(f"<p class=note>{_e(t['indisponible'])}</p>")
    if s.code == "terrains" and isinstance(s.note, dict):
        c = s.note["criteres"]
        crit = [f"{c[k]}" + {"surface_min_m2": " m² min.", "budget_max_dt": " DT max."}.get(k, "")
                for k in ("gouvernorat", "surface_min_m2", "budget_max_dt", "pres_de") if c.get(k) is not None]
        if s.note.get("rayon_km"):
            crit.append(t["rayon"].format(r=s.note["rayon_km"]))
        h.append(f"<p class=note>{_e(t['criteres'])} : {_e(' · '.join(crit))}</p>")
        h.append(f"<p>{_e(t['lots_trouves'].format(n=s.note['total']) if s.note['total'] else t['aucun_lot'])}</p>")
    elif s.note == "aucune_source":
        h.append(f"<p class=note>{_e(t['aucune_source'])}</p>")
    h += [_carte(x, t) for x in s.elements]
    phrases = [t["avert"].get(a) for a in _avertissements(s.avertissements, r)]
    phrases = [p for p in dict.fromkeys(phrases) if p and p not in dits]
    dits.update(phrases)
    if phrases:
        h.append(f"<div class=av><strong>{_e(t['a_savoir'])}</strong><ul>"
                 + "".join(f"<li>{_e(p)}</li>" for p in phrases) + "</ul></div>")
    h.append("</section>")
    return "".join(h)


def rendre(e: Etude, nonce: str, jour: date | None = None) -> str:
    t = TEXTES.get(e.langue, TEXTES["fr"])
    sens = "rtl" if e.langue == "ar" else "ltr"
    jour = jour or date.today()
    projet = "".join(f"<dt>{_e(q)}</dt>" + (f"<dd>{_e(r)}</dd>" if r is not None else f"<dd class=vide>{_e(t['non_precise'])}</dd>")
                     for q, r in e.projet)
    # En bref : réponses clés (dans l'ordre des questions) et organismes à contacter en premier
    resume = " · ".join(r for _q, r in e.projet[:5] if r)
    contacts = ", ".join(f"<strong>{_e(c.titre)}</strong>" + (f" — {_lien(c.url, t)}" if _lien(c.url, t) else "")
                         for c in e.contacts)
    bref = (f"<section class=bref><h2>{_e(t['en_bref'])}</h2>"
            + (f"<p><b>{_e(t['votre_projet'])} :</b> {_e(resume)}</p>" if resume else "")
            + (f"<p><b>{_e(t['contacter'])} :</b> {contacts}</p>" if contacts else "")
            + f"<p class=note>{_e(t['extraits'])}</p></section>")
    presentes, dits = {s.code for s in e.sections}, set()
    # Étapes : organismes (toujours), terrain (si la section existe), démarches (si la section existe)
    etapes = "".join(f"<li>{_e(x)}</li>" for x, garder in zip(t["etapes"], (True, "terrains" in presentes,
                                                                             "demarches" in presentes)) if garder)
    return (f"<!doctype html><html lang=\"{_e(e.langue)}\" dir=\"{sens}\"><head><meta charset=\"utf-8\">"
            f"<meta name=\"viewport\" content=\"width=device-width,initial-scale=1\"><title>{_e(t['titre'])}</title>"
            f"<style>{STYLE}</style></head><body>"
            f"<header><div><h1>{_e(t['titre'])}</h1><p>{_e(t['sous'].format(j=jour.strftime('%d/%m/%Y')))}</p></div>"
            f"<button type=button id=imprimer>{_e(t['imprimer'])}</button></header>"
            + bref
            + f"<section><h2>{_e(t['projet'])}</h2><dl>{projet}</dl></section>"
            + "".join(_section(s, t, e.reponses, dits) for s in e.sections)
            + f"<section><h2>{_e(t['suite'])}</h2><ol>{etapes}</ol></section>"
            f"<p class=limites>{_e(t['limites'].format(d=DATE_INSTANTANE_AFI.strftime('%d/%m/%Y')))}</p>"
            f"<script nonce=\"{nonce}\">document.getElementById('imprimer').addEventListener('click',()=>window.print())</script>"
            "</body></html>")


@router.get("/etude", response_class=HTMLResponse, include_in_schema=False)
def page_etude(request: Request) -> HTMLResponse:
    langue = request.query_params.get("langue", "fr")
    langue = langue if langue in TEXTES else "fr"
    reponses = {}
    for k, v in request.query_params.multi_items():
        if k.startswith("r.") and _CODE.match(k[2:]) and len(v) <= 300 and len(reponses) < 20:
            reponses[k[2:]] = v
    nonce = secrets.token_urlsafe(16)
    html = rendre(construire(reponses, langue), nonce)
    return HTMLResponse(html, headers={
        "Content-Security-Policy": f"default-src 'none'; style-src 'unsafe-inline'; script-src 'nonce-{nonce}'; "
                                   "img-src 'self' data:; base-uri 'none'; form-action 'none'; frame-ancestors 'none'",
        "Referrer-Policy": "no-referrer", "X-Content-Type-Options": "nosniff", "Cache-Control": "no-store"})
