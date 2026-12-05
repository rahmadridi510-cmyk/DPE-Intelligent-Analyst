import asyncio
import csv
import time
from pathlib import Path

from agent.service import traiter_question_detaillee_async
from test_automatique import charger_attendus, verifier_reponse


BASE_DIR = Path(__file__).resolve().parent
DATASET = BASE_DIR / "data" / "dpe_villeurbanne_nettoye.csv"


# Nouvelles formulations pour tester la robustesse
TESTS = [
    {
        "question": "Combien de lignes contient le fichier ?",
        "mode": "nombre",
        "attendu": "lignes",
        "plan": "diagnostic_dataset"
    },
    {
        "question": "Quel est le nombre de colonnes du fichier ?",
        "mode": "libelle",
        "libelle": "nombre de colonnes",
        "attendu": "colonnes",
        "plan": "diagnostic_dataset"
    },
    {
        "question": "Quel est le nombre de doublons présents ?",
        "mode": "libelle",
        "libelle": "nombre de doublons",
        "attendu": "doublons",
        "plan": "diagnostic_dataset"
    },
    {
        "question": "Donne-moi la consommation énergétique moyenne du dataset.",
        "mode": "nombre",
        "attendu": "consommation_moyenne",
        "plan": "obtenir_statistiques"
    },
    {
        "question": "Donne-moi la surface moyenne des logements.",
        "mode": "nombre",
        "attendu": "surface_moyenne",
        "plan": "executer_requete_sql"
    },
    {
        "question": "Quel est le nombre de logements ayant une classe DPE C ?",
        "mode": "nombre",
        "attendu": "logements_dpe_c",
        "plan": "executer_requete_sql"
    },
    {
        "question": "Combien de logements ont une surface de plus de 100 m² ?",
        "mode": "nombre",
        "attendu": "surface_superieure_100",
        "plan": "executer_requete_sql"
    },
    {
        "question": "Quel est le nombre de logements dont l'isolation est insuffisante ?",
        "mode": "nombre",
        "attendu": "isolation_insuffisante",
        "plan": "executer_requete_sql"
    },
    {
        "question": "Quelle est la classe DPE qui revient le plus souvent ?",
        "mode": "classe",
        "attendu": "classe_plus_frequente",
        "plan": "obtenir_repartition_dpe"
    },
    {
        "question": "Quelles variables sont liées à la consommation énergétique ?",
        "mode": "nombre",
        "attendu": "correlation_cout_consommation",
        "plan": "obtenir_correlations"
    }
]


async def main():

    references = charger_attendus()
    rapport = []

    print("\n========== TESTS DE ROBUSTESSE ==========\n")

    for numero, test in enumerate(TESTS, start=1):

        question = test["question"]
        valeur_attendue = references[test["attendu"]]

        test_verification = {
            "mode": test["mode"],
            "attendu": valeur_attendue
        }

        if test["mode"] == "libelle":
            test_verification["libelle"] = test["libelle"]

        debut = time.perf_counter()

        print(f"\n[{numero}/{len(TESTS)}] {question}")

        try:

            details = await traiter_question_detaillee_async(
                question,
                str(DATASET)
            )

            reponse = str(details.get("reponse", ""))
            erreur = details.get("erreur")
            plan_obtenu = details.get("plan", [])

            duree = round(
                time.perf_counter() - debut,
                2
            )

            reponse_ok = (
                bool(reponse.strip())
                and verifier_reponse(
                    test_verification,
                    reponse
                )
            )

            plan_ok = test["plan"] in plan_obtenu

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
            print("Valeur attendue :", valeur_attendue)
            print("Plan attendu :", test["plan"])
            print("Plan obtenu :", plan_obtenu)
            print("Réponse validée :", reponse_ok)
            print("Plan validé :", plan_ok)
            print("Réponse :", reponse)
            print("Durée :", duree, "secondes")

            rapport.append({
                "question": question,
                "resultat": resultat,
                "valeur_attendue": valeur_attendue,
                "reponse_validee": reponse_ok,
                "plan_attendu": test["plan"],
                "plan_obtenu": str(plan_obtenu),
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
                "valeur_attendue": valeur_attendue,
                "reponse_validee": False,
                "plan_attendu": test["plan"],
                "plan_obtenu": "",
                "plan_valide": False,
                "reponse": "",
                "erreur": str(e),
                "duree": round(
                    time.perf_counter() - debut,
                    2
                )
            })

    fichier = BASE_DIR / "rapport_tests_robustesse.csv"

    champs = [
        "question",
        "resultat",
        "valeur_attendue",
        "reponse_validee",
        "plan_attendu",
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

    print("\n========== BILAN ROBUSTESSE ==========")
    print("Questions testées :", len(rapport))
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