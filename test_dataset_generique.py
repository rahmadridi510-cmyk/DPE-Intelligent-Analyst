import asyncio
import csv
import re
import time
from pathlib import Path

import pandas as pd

from agent.service import traiter_question_detaillee_async


BASE_DIR = Path(__file__).resolve().parent
DATASET = BASE_DIR / "data" / "uploads" / "employes_test.csv"


def charger_references():

    if not DATASET.exists():
        raise FileNotFoundError(
            f"Dataset introuvable : {DATASET}"
        )

    df = pd.read_csv(DATASET)

    references = {
        "lignes": len(df),
        "colonnes": len(df.columns),
        "doublons": int(df.duplicated().sum()),
        "manquantes": {
            colonne: int(nombre)
            for colonne, nombre in df.isna().sum().items()
            if nombre > 0
        },
        "age_moyen": round(
            float(df["age"].mean()), 2
        ),
        "salaire_moyen": round(
            float(df["salaire"].mean()), 2
        ),
        "salaire_superieur_3000": int(
            (df["salaire"] > 3000).sum()
        )
    }

    return references


def extraire_nombres(texte):

    texte = re.sub(
        r"(?<=\d)[ \u00a0](?=\d{3}(?:\D|$))",
        "",
        str(texte)
    )

    valeurs = re.findall(
        r"(?<!\d)[+-]?\d+(?:[.,]\d+)?(?!\d)",
        texte
    )

    return [
        float(valeur.replace(",", "."))
        for valeur in valeurs
    ]


def verifier_nombre(reponse, attendu):

    nombres = extraire_nombres(reponse)
    attendu = float(attendu)

    if attendu == 0:

        if any(abs(nombre) < 0.005 for nombre in nombres):
            return True

        texte = reponse.lower()

        expressions_zero = [
            r"\baucun\b",
            r"\baucune\b",
            r"\bpas de\b",
            r"n['’]y a pas",
            r"\bzéro\b",
            r"\bzero\b"
        ]

        return any(
            re.search(expression, texte)
            for expression in expressions_zero
        )

    return any(
        abs(nombre - attendu) < 0.005
        for nombre in nombres
    )


def verifier_valeurs_manquantes(reponse, attendus):

    texte = reponse.lower()

    for colonne, nombre in attendus.items():

        motif = (
            re.escape(colonne.lower())
            + r"[^\n]*?"
            + re.escape(str(nombre))
        )

        if not re.search(motif, texte):
            return False

    return True


def creer_tests(ref):

    return [
        {
            "question": "Combien de lignes contient ce dataset ?",
            "type": "nombre",
            "attendu": ref["lignes"],
            "outil": "diagnostic_dataset"
        },
        {
            "question": "Combien de colonnes contient ce dataset ?",
            "type": "nombre",
            "attendu": ref["colonnes"],
            "outil": "diagnostic_dataset"
        },
        {
            "question": "Combien de doublons contient ce dataset ?",
            "type": "nombre",
            "attendu": ref["doublons"],
            "outil": "diagnostic_dataset"
        },
        {
            "question": (
                "Combien de valeurs manquantes contient chaque colonne "
                "de ce dataset ?"
            ),
            "type": "manquantes",
            "attendu": ref["manquantes"],
            "outil": "diagnostic_dataset"
        },
        {
            "question": "Quel est l'âge moyen des employés ?",
            "type": "nombre",
            "attendu": ref["age_moyen"],
            "outil": "obtenir_statistiques"
        },
        {
            "question": "Quel est le salaire moyen des employés ?",
            "type": "nombre",
            "attendu": ref["salaire_moyen"],
            "outil": "obtenir_statistiques"
        },
        {
            "question": (
                "Combien d'employés ont un salaire supérieur à 3000 ?"
            ),
            "type": "nombre",
            "attendu": ref["salaire_superieur_3000"],
            "outil": "executer_requete_sql"
        }
    ]


async def main():

    references = charger_references()
    tests = creer_tests(references)

    rapport = []

    print("\n========== TESTS DATASET GENERIQUE ==========\n")

    print("Dataset :", DATASET.name)

    for nom, valeur in references.items():
        print(f"{nom} : {valeur}")

    for numero, test in enumerate(tests, start=1):

        question = test["question"]

        print(f"\n[{numero}/{len(tests)}] {question}")

        debut = time.perf_counter()

        try:

            details = await traiter_question_detaillee_async(
                question,
                str(DATASET)
            )

            reponse = str(details.get("reponse", ""))
            erreur = details.get("erreur")
            plan = details.get("plan", [])

            duree = round(
                time.perf_counter() - debut,
                2
            )

            if test["type"] == "manquantes":

                reponse_ok = verifier_valeurs_manquantes(
                    reponse,
                    test["attendu"]
                )

            else:

                reponse_ok = verifier_nombre(
                    reponse,
                    test["attendu"]
                )

            plan_ok = (
                test["outil"] in plan
                if isinstance(plan, list)
                else False
            )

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

            print("Résultat :", resultat)
            print("Valeur attendue :", test["attendu"])
            print("Outil attendu :", test["outil"])
            print("Plan obtenu :", plan)
            print("Réponse validée :", reponse_ok)
            print("Plan validé :", plan_ok)
            print("Réponse :", reponse)
            print("Durée :", duree, "secondes")

            rapport.append({
                "question": question,
                "resultat": resultat,
                "attendu": str(test["attendu"]),
                "reponse_validee": reponse_ok,
                "outil_attendu": test["outil"],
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
                "outil_attendu": test["outil"],
                "plan_obtenu": "",
                "plan_valide": False,
                "reponse": "",
                "erreur": str(e),
                "duree": round(
                    time.perf_counter() - debut,
                    2
                )
            })

    fichier = BASE_DIR / "rapport_dataset_generique.csv"

    champs = [
        "question",
        "resultat",
        "attendu",
        "reponse_validee",
        "outil_attendu",
        "plan_obtenu",
        "plan_valide",
        "reponse",
        "erreur",
        "duree"
    ]

    with open(
        fichier,
        "w",
        newline="",
        encoding="utf-8-sig"
    ) as f:

        writer = csv.DictWriter(
            f,
            fieldnames=champs
        )

        writer.writeheader()
        writer.writerows(rapport)

    reussis = sum(
        r["resultat"] == "REUSSI"
        for r in rapport
    )

    erreurs = sum(
        r["resultat"] == "ERREUR TECHNIQUE"
        for r in rapport
    )

    print("\n========== BILAN FINAL ==========")
    print("Tests effectués :", len(rapport))
    print("Tests réussis :", reussis)
    print("Tests échoués :", len(rapport) - reussis)
    print("Erreurs techniques :", erreurs)

    print(
        "Taux de réussite :",
        round(reussis / len(rapport) * 100, 2),
        "%"
    )

    print("Rapport :", fichier)


if __name__ == "__main__":
    asyncio.run(main())