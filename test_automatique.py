import asyncio
import csv
import re
import time
import unicodedata
from pathlib import Path

import pandas as pd

from agent.service import traiter_question_detaillee_async


BASE_DIR = Path(__file__).resolve().parent
DATASET = BASE_DIR / "data" / "dpe_villeurbanne_nettoye.csv"


# ============================================================
# 1. PREPARATION DES DONNEES DE REFERENCE
# ============================================================

def charger_attendus():
    if not DATASET.exists():
        raise FileNotFoundError(
            f"Dataset introuvable : {DATASET}"
        )

    df = pd.read_csv(DATASET)

    correlation = df[
        "conso_5_usages_ep"
    ].corr(
        df["cout_total_5_usages"]
    )

    return {
        "lignes": len(df),
        "colonnes": len(df.columns),
        "doublons": int(df.duplicated().sum()),

        "consommation_moyenne": round(
            float(
                df["conso_5_usages_par_m2_ep"].mean()
            ),
            2
        ),

        "surface_moyenne": round(
            float(
                df["surface_habitable_logement"].mean()
            ),
            2
        ),

        "logements_dpe_c": int(
            (df["etiquette_dpe"] == "C").sum()
        ),

        "classe_plus_frequente": str(
            df["etiquette_dpe"].mode().iloc[0]
        ),

        "surface_superieure_100": int(
            (
                df["surface_habitable_logement"] > 100
            ).sum()
        ),

        "isolation_insuffisante": int(
            (
                df["qualite_isolation_enveloppe"]
                == "insuffisante"
            ).sum()
        ),

        "correlation_cout_consommation": round(
            float(correlation),
            2
        )
    }


# ============================================================
# 2. NORMALISATION DES TEXTES
# ============================================================

def normaliser_texte(texte):
    texte = str(texte).lower()

    texte = unicodedata.normalize(
        "NFKD",
        texte
    )

    texte = "".join(
        caractere
        for caractere in texte
        if not unicodedata.combining(caractere)
    )

    return texte


# ============================================================
# 3. VERIFICATION DES VALEURS NUMERIQUES
# ============================================================

def extraire_nombres(texte):
    texte = str(texte)

    # Supprimer les espaces utilisés comme séparateurs
    # de milliers : 9 998 devient 9998.
    texte = re.sub(
        r"(?<=\d)[ \u00a0](?=\d{3}(?:\D|$))",
        "",
        texte
    )

    valeurs = re.findall(
        r"(?<!\d)[+-]?\d+(?:[.,]\d+)?(?!\d)",
        texte
    )

    nombres = []

    for valeur in valeurs:
        try:
            nombres.append(
                float(valeur.replace(",", "."))
            )
        except ValueError:
            continue

    return nombres


def contient_nombre(texte, attendu):
    nombres = extraire_nombres(texte)

    attendu = float(attendu)

    return any(
        abs(nombre - attendu) < 0.005
        for nombre in nombres
    )


# ============================================================
# 4. VERIFICATION DU CONTENU DES REPONSES
# ============================================================

def verifier_reponse(test, reponse):

    mode = test["mode"]
    attendu = test["attendu"]

    texte_normalise = normaliser_texte(reponse)

    # Vérification d'une valeur associée à un libellé.
    if mode == "libelle":

        libelle = normaliser_texte(
            test["libelle"]
        )

        motif = (
            re.escape(libelle)
            + r"\s*:\s*([0-9][0-9\s.,]*)"
        )

        correspondance = re.search(
            motif,
            texte_normalise
        )

        if not correspondance:
            return False

        valeur = correspondance.group(1)

        try:
            valeur = float(
                valeur.replace(" ", "").replace(",", ".")
            )
        except ValueError:
            return False

        return abs(valeur - float(attendu)) < 0.005

    # Vérification d'une valeur numérique.
    if mode == "nombre":
        return contient_nombre(
            reponse,
            attendu
        )

    # Vérification de la classe DPE la plus fréquente.
    if mode == "classe":
        motif = (
            r"classe la plus representee\s*:\s*"
            + re.escape(str(attendu).lower())
            + r"\b"
        )

        return bool(
            re.search(motif, texte_normalise)
        )

    # Vérification d'un texte attendu.
    if mode == "texte":
        return (
            normaliser_texte(attendu)
            in texte_normalise
        )

    return False


# ============================================================
# 5. DEFINITION DES TESTS
# ============================================================

def creer_tests(attendus):

    return [
        {
            "question": "Combien de lignes contient ce dataset ?",
            "mode": "libelle",
            "libelle": "nombre de lignes",
            "attendu": attendus["lignes"],
            "plan_attendu": "diagnostic_dataset"
        },
        {
            "question": "Combien de colonnes contient ce dataset ?",
            "mode": "libelle",
            "libelle": "nombre de colonnes",
            "attendu": attendus["colonnes"],
            "plan_attendu": "diagnostic_dataset"
        },
        {
            "question": "Combien de doublons contient ce dataset ?",
            "mode": "libelle",
            "libelle": "nombre de doublons",
            "attendu": attendus["doublons"],
            "plan_attendu": "diagnostic_dataset"
        },
        {
            "question": "Quelle est la consommation énergétique moyenne ?",
            "mode": "nombre",
            "attendu": attendus["consommation_moyenne"],
            "plan_attendu": "obtenir_statistiques"
        },
        {
            "question": "Quelle est la surface habitable moyenne ?",
            "mode": "nombre",
            "attendu": attendus["surface_moyenne"],
            "plan_attendu": "executer_requete_sql"
        },
        {
            "question": "Combien de logements appartiennent à la classe DPE C ?",
            "mode": "nombre",
            "attendu": attendus["logements_dpe_c"],
            "plan_attendu": "executer_requete_sql"
        },
        {
            "question": "Quelle est la classe DPE la plus fréquente ?",
            "mode": "classe",
            "attendu": attendus["classe_plus_frequente"],
            "plan_attendu": "obtenir_repartition_dpe"
        },
        {
            "question": "Combien de logements ont une surface supérieure à 100 m² ?",
            "mode": "nombre",
            "attendu": attendus["surface_superieure_100"],
            "plan_attendu": "executer_requete_sql"
        },
        {
            "question": "Combien de logements ont une isolation insuffisante ?",
            "mode": "nombre",
            "attendu": attendus["isolation_insuffisante"],
            "plan_attendu": "executer_requete_sql"
        },
        {
            "question": "Quelles sont les variables les plus corrélées à la consommation énergétique ?",
            "mode": "nombre",
            "attendu": attendus["correlation_cout_consommation"],
            "plan_attendu": "obtenir_correlations"
        }
    ]


# ============================================================
# 6. EXECUTION DES TESTS
# ============================================================

async def main():

    attendus = charger_attendus()
    tests = creer_tests(attendus)

    rapport = []

    print("\n========== VALEURS DE REFERENCE ==========\n")

    for nom, valeur in attendus.items():
        print(f"{nom} : {valeur}")

    print("\n========== TEST AUTOMATIQUE DE L'AGENT ==========\n")

    for numero, test in enumerate(tests, start=1):

        question = test["question"]

        print(
            f"\n[{numero}/{len(tests)}] {question}"
        )

        debut = time.perf_counter()

        try:

            details = await traiter_question_detaillee_async(
                question,
                str(DATASET)
            )

            reponse = str(
                details.get("reponse", "")
            )

            erreur = details.get("erreur")

            plan = details.get("plan", [])

            if not isinstance(plan, list):
                plan = []

            duree = round(
                time.perf_counter() - debut,
                2
            )

            # Vérification de la réponse.
            reponse_ok = (
                bool(reponse.strip())
                and verifier_reponse(test, reponse)
            )

            # Vérification du plan d'exécution.
            plan_ok = (
                test["plan_attendu"] in plan
            )

            # Détermination du statut final.
            if erreur:

                resultat = "ERREUR TECHNIQUE"

            elif not reponse.strip():

                resultat = "REPONSE VIDE"

            elif not reponse_ok:

                resultat = "REPONSE INCORRECTE"

            elif not plan_ok:

                resultat = "PLAN INATTENDU"

            else:

                resultat = "REUSSI"

            print("\nRésultat :", resultat)

            print(
                "Valeur attendue :",
                test["attendu"]
            )

            print(
                "Plan attendu :",
                test["plan_attendu"]
            )

            print(
                "Plan obtenu :",
                plan
            )

            print(
                "Réponse validée :",
                reponse_ok
            )

            print(
                "Plan validé :",
                plan_ok
            )

            print("Réponse :", reponse)
            print("Durée :", duree, "secondes")

            rapport.append({
                "question": question,
                "resultat": resultat,
                "attendu": str(test["attendu"]),
                "reponse_validee": reponse_ok,
                "plan_attendu": test["plan_attendu"],
                "plan_obtenu": str(plan),
                "plan_valide": plan_ok,
                "reponse": reponse,
                "erreur": str(erreur or ""),
                "duree": duree
            })

        except Exception as e:

            print("ERREUR :", e)

            rapport.append({
                "question": question,
                "resultat": "ERREUR TECHNIQUE",
                "attendu": str(test["attendu"]),
                "reponse_validee": False,
                "plan_attendu": test["plan_attendu"],
                "plan_obtenu": "",
                "plan_valide": False,
                "reponse": "",
                "erreur": str(e),
                "duree": round(
                    time.perf_counter() - debut,
                    2
                )
            })

    # ========================================================
    # 7. GENERATION DU RAPPORT CSV
    # ========================================================

    fichier_rapport = (
        BASE_DIR / "rapport_tests_agent.csv"
    )

    champs = [
        "question",
        "resultat",
        "attendu",
        "reponse_validee",
        "plan_attendu",
        "plan_obtenu",
        "plan_valide",
        "reponse",
        "erreur",
        "duree"
    ]

    with open(
        fichier_rapport,
        "w",
        newline="",
        encoding="utf-8-sig"
    ) as fichier:

        writer = csv.DictWriter(
            fichier,
            fieldnames=champs
        )

        writer.writeheader()
        writer.writerows(rapport)

    # ========================================================
    # 8. BILAN FINAL
    # ========================================================

    reussis = sum(
        1 for r in rapport
        if r["resultat"] == "REUSSI"
    )

    erreurs_techniques = sum(
        1 for r in rapport
        if r["resultat"] == "ERREUR TECHNIQUE"
    )

    incorrectes = sum(
        1 for r in rapport
        if r["resultat"] in [
            "REPONSE INCORRECTE",
            "REPONSE VIDE",
            "PLAN INATTENDU"
        ]
    )

    print("\n========== BILAN FINAL ==========")

    print("Questions testées :", len(rapport))
    print("Tests réussis :", reussis)
    print("Réponses incorrectes :", incorrectes)
    print("Erreurs techniques :", erreurs_techniques)

    print(
        "Taux de réussite :",
        round(
            reussis / len(rapport) * 100,
            2
        ),
        "%"
    )

    print(
        "Rapport créé :",
        fichier_rapport
    )


if __name__ == "__main__":
    asyncio.run(main())