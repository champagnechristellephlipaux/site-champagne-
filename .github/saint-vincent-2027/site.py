"""Apply the approved January changes and verify the corresponding Netlify deploy."""

import json
import re
import subprocess
import sys
import time
from datetime import date
from html import unescape
from pathlib import Path
from urllib.error import URLError
from urllib.request import urlopen


SITE = "https://www.champagne-christelle-phlipaux.com"
NETLIFY = "https://api.netlify.com/api/v1/sites/c4b6be1b-d835-48c1-82ee-e2a7f975d096"
PROGRAMME = "https://www.vignerons-les-riceys.com/saint-vincent-les-riceys/"
ARTICLE = Path("saint-vincent-vignerons-cote-des-bar.html")
SITEMAP = Path("sitemap.xml")
PUBLICATION = Path(__file__).with_name("publication.patch")
GIFT_HEADING = "Le coffret découverte à offrir"
EVENT_ID = 'id="saint-vincent-riceys-2027"'
EVENT_BOX = rf"\n[ \t]*<aside\b[^>]*{EVENT_ID}[^>]*>.*?</aside>\n"
APPROVED_FILES = {"_redirects", "cadeaux.html", "journal.html", ARTICLE.name, SITEMAP.name}


def read_url(url):
    with urlopen(url, timeout=15) as result:
        return result.read().decode("utf-8")


def programme_verifie():
    try:
        page = read_url(PROGRAMME)
    except (OSError, UnicodeError) as error:
        print(f"Programme inaccessible, article publié sans encadré : {error}")
        return False

    text = " ".join(unescape(re.sub(r"<[^>]*>", " ", page)).casefold().split())
    return all(
        phrase in text
        for phrase in ("23 janvier 2027", "départ de l’église de riceys bas", "cérémonie", "billetterie")
    )


def remplacer_unique(text, pattern, replacement, flags=0):
    text, count = re.subn(pattern, replacement, text, flags=flags)
    if count != 1:
        raise ValueError(f"Un seul emplacement attendu, trouvé {count} : {pattern}")
    return text


def retirer_encadre(text):
    return remplacer_unique(text, EVENT_BOX, "", re.S)


def mettre_a_jour_sitemap(fichiers, jour):
    sitemap = SITEMAP.read_text(encoding="utf-8")
    for fichier in fichiers:
        adresse = re.escape(f"{SITE}/{fichier}")
        sitemap = remplacer_unique(
            sitemap, rf"(<loc>{adresse}</loc>\s*<lastmod>)\d{{4}}-\d\d-\d\d",
            lambda m: m[1] + jour.isoformat(),
        )
    SITEMAP.write_text(sitemap, encoding="utf-8")


def preparer(jour):
    if not date(2027, 1, 4) <= jour <= date(2027, 1, 31):
        raise ValueError("Date hors du calendrier approuvé")

    if not ARTICLE.exists():
        subprocess.run(["git", "apply", "--3way", str(PUBLICATION)], check=True)
        texte = ARTICLE.read_text(encoding="utf-8")
        texte = texte.replace("2027-01-04", jour.isoformat())
        texte = texte.replace("4 janvier 2027", f"{jour.day} janvier 2027")
        if jour >= date(2027, 1, 23) or not programme_verifie():
            texte = retirer_encadre(texte)
        ARTICLE.write_text(texte, encoding="utf-8")
        mettre_a_jour_sitemap((ARTICLE.name, "cadeaux.html", "journal.html"), jour)
    elif jour >= date(2027, 1, 25):
        texte = ARTICLE.read_text(encoding="utf-8")
        if EVENT_ID in texte:
            texte = retirer_encadre(texte)
            texte = remplacer_unique(
                texte, r'("dateModified": ")\d{4}-\d\d-\d\d',
                lambda m: m[1] + jour.isoformat(),
            )
            texte = remplacer_unique(
                texte, r'(<p class="small article-meta">\s*[^<]+<time[^>]+>[^<]+</time>)',
                lambda m: (
                    m[1] + "\n              · Mis à jour le\n"
                    f'              <time datetime="{jour}">{jour.day} janvier 2027</time>'
                ),
            )
            ARTICLE.write_text(texte, encoding="utf-8")
            mettre_a_jour_sitemap((ARTICLE.name,), jour)

    changements = subprocess.check_output(
        ["git", "diff", "--name-only", "HEAD"], text=True
    ).splitlines()
    if set(changements) - APPROVED_FILES:
        raise ValueError(f"Modifications hors de la liste approuvée : {changements}")

    verifier_contenu(
        ARTICLE.read_text(encoding="utf-8"),
        Path("journal.html").read_text(encoding="utf-8"),
        Path("cadeaux.html").read_text(encoding="utf-8"),
        SITEMAP.read_text(encoding="utf-8"),
    )
    print(f"Contenu prêt pour le {jour}. Fichiers modifiés : {', '.join(changements) or 'aucun'}.")


def verifier_contenu(article, journal, cadeaux, sitemap):
    if (
        "La Saint-Vincent des vignerons en Côte des Bar" not in article
        or f'href="{ARTICLE.name}"' not in journal
        or GIFT_HEADING not in cadeaux
        or f"<loc>{SITE}/{ARTICLE.name}</loc>" not in sitemap
    ):
        raise ValueError("L’article, le titre Cadeaux, le lien du Journal ou le sitemap manque.")


def verifier(commit):
    encadre_attendu = EVENT_ID in ARTICLE.read_text(encoding="utf-8")
    for tentative in range(30):
        try:
            deploy = json.loads(read_url(NETLIFY))["published_deploy"]
            if deploy["commit_ref"] == commit and deploy["state"] == "ready":
                article, journal, cadeaux, sitemap = (
                    read_url(f"{SITE}/{name}?verification={commit}")
                    for name in (ARTICLE.name, "journal.html", "cadeaux.html", SITEMAP.name)
                )
                verifier_contenu(article, journal, cadeaux, sitemap)
                if (EVENT_ID in article) == encadre_attendu:
                    print(f"Déploiement Netlify vérifié : {commit}")
                    return
            print(f"En attente du commit publié ({tentative + 1}/30).")
        except (URLError, OSError, ValueError, KeyError) as error:
            print(f"Vérification en attente ({tentative + 1}/30) : {error}")
        time.sleep(15)
    raise RuntimeError(f"Mise en ligne Netlify non confirmée pour {commit}")


if __name__ == "__main__":
    action, arg = sys.argv[1:]
    if action == "preparer":
        preparer(date.fromisoformat(arg))
    elif action == "verifier":
        verifier(arg)
    else:
        raise ValueError(f"Action inconnue : {action}")
