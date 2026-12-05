import asyncio
import csv
import time
from pathlib import Path

import pandas as pd

from agent.service import traiter_question_detaillee_async
from test_automatique import extraire_nombres


BASE_DIR = Path(__file__).resolve().parent
DATASET = BASE_DIR / "data" / "dpe_villeurbanne_nettoye.csv"


# ============================================================
# 1. CALCUL DES RESULTATS DE REFERENCE
# ============================================================

def charger_donnees():

    if not DATASET.exists():
        raise FileNotFoundError(
            f"Dataset introuvable : {DATASET}"
        )

    df = pd.read_csv(DATASET)

    df["annee_construction"] = pd.to_numeric(
        df["annee_construction"],
        errors="coerce"
    )

    df["surface_habitable_logement"] = pd.to_numeric(
        df["surface_habitable_logement"],
        errors="coerce"
    )

    df["conso_5_usages_par_m2_ep"] = pd.to_numeric(
        df["conso_5_usages_par_m2_ep"],
        errors="coerce"
    )

    df["etiquette_dpe"] = (
        df["etiquette_dpe"]
        .astype(str)
        .str.strip()
        .str.upper()
    )

    df["qualite_isolation_enveloppe"] = (
        df["qualite_isolation_enveloppe"]
        .astype(str)
        .str.strip()
        .str.lower()
    )

    return df


def moyenne(colonne):

    resultat = colonne.mean()

    if pd.isna(resultat):
        raise ValueError(
            "Impossible de calculer une moyenne : "
            "aucune donnée disponible."
        )

    return round(float(resultat), 2)


# ============================================================
# 2. PREPARATION DES TESTS
# ============================================================

def construire_tests(df):

    annee = df["annee_construction"]
    surface = df["surface_habitable_logement"]
    consommation = df["conso_5_usages_par_m2_ep"]

    classe_c = df["etiquette_dpe"] == "C"
    classe_d = df["etiquette_dpe"] == "D"

    # Test 1 : classe C + construction avant 1948
    filtre_1 = classe_c & (annee < 1948)

    # Test 2 : consommation moyenne, classe C + avant 1948
    filtre_2 = filtre_1 & consommation.notna()

    # Test 3 : classe C + surface supérieure à 100 m²
    filtre_3 = classe_c & (surface > 100)

    # Test 4 : comparaison des consommations C et D
    filtre_c = classe_c & consommation.notna()
    filtre_d = classe_d & consommation.notna()

    # Test 5 : isolation insuffisante + période 1948-1974
    filtre_5 = (
        (annee >= 1948)
        & (annee <= 1974)
        & (
            df["qualite_isolation_enveloppe"]
            == "insuffisante"
        )
    )

    # Test 6 : surface moyenne, classe C + après 2000
    filtre_6 = (
        classe_c
        & (annee > 2000)
        & surface.notna()
    )

    return [

        {
            "question": (
                "Combien de logements de classe DPE C "
                "ont été construits avant 1948 ?"
            ),
            "attendus": [
                int(filtre_1.sum())
            ]
        },

        {
            "question": (
                "Quelle est la consommation énergétique moyenne "
                "des logements de classe DPE C construits avant 1948 ?"
            ),
            "attendus": [
                moyenne(consommation[filtre_2])
            ]
        },

        {
            "question": (
                "Combien de logements de classe DPE C "
                "ont une surface habitable supérieure à 100 m² ?"
            ),
            "attendus": [
                int(filtre_3.sum())
            ]
        },

        {
            "question": (
                "Compare la consommation énergétique moyenne "
                "des logements de classe D et de classe C."
            ),
            "attendus": [
                moyenne(consommation[filtre_d]),
                moyenne(consommation[filtre_c])
            ]
        },

        {
            "question": (
                "Combien de logements construits entre 1948 et 1974 "
                "ont une isolation insuffisante ?"
            ),
            "attendus": [
                int(filtre_5.sum())
            ]
        },

        {
            "question": (
                "Quelle est la surface habitable moyenne "
                "des logements de classe DPE C construits après 2000 ?"
            ),
            "attendus": [
                moyenne(surface[filtre_6])
            ]
        }
    ]


# ============================================================
# 3. VALIDATION DES RESULTATS
# ============================================================

def nombre_present(reponse, attendu):

    nombres = extraire_nombres(reponse)

    attendu = float(attendu)

    return any(
        abs(nombre - attendu) < 0.005
        for nombre in nombres
    )


def verifier_reponse(reponse, attendus):

    if not reponse.strip():
        return False

    return all(
        nombre_present(reponse, attendu)
        for attendu in attendus
    )


# ============================================================
# 4. EXECUTION
# ============================================================

async def main():

    df = charger_donnees()
    tests = construire_tests(df)

    rapport = []

    print("\n========== TESTS DES REQUETES COMPLEXES ==========\n")

    print("Dataset :", DATASET.name)
    print("Nombre de logements :", len(df))
    print("Nombre de tests :", len(tests))

    for numero, test in enumerate(tests, start=1):

        question = test["question"]
        attendus = test["attendus"]

        print(
            f"\n[{numero}/{len(tests)}] {question}"
        )

        print("Valeurs attendues :", attendus)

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

            duree = round(
                time.perf_counter() - debut,
                2
            )

            reponse_ok = verifier_reponse(
                reponse,
                attendus
            )

            plan_ok = (
                isinstance(plan, list)
                and plan == ["executer_requete_sql"]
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

            print("\nRésultat :", resultat)
            print("Plan obtenu :", plan)
            print("Réponse validée :", reponse_ok)
            print("Plan validé :", plan_ok)
            print("Requête SQL :", details.get("requete_sql"))
            print("Réponse :", reponse)
            print("Durée :", duree, "secondes")

            rapport.append({
                "question": question,
                "resultat": resultat,
                "valeurs_attendues": str(attendus),
                "reponse_validee": reponse_ok,
                "plan_obtenu": str(plan),
                "plan_valide": plan_ok,
                "requete_sql": str(
                    details.get("requete_sql") or ""
                ),
                "reponse": reponse,
                "erreur": str(erreur or ""),
                "duree": duree
            })

        except Exception as e:

            print("ERREUR :", e)

            rapport.append({
                "question": question,
                "resultat": "ERREUR TECHNIQUE",
                "valeurs_attendues": str(attendus),
                "reponse_validee": False,
                "plan_obtenu": "",
                "plan_valide": False,
                "requete_sql": "",
                "reponse": "",
                "erreur": str(e),
                "duree": round(
                    time.perf_counter() - debut,
                    2
                )
            })

    # ========================================================
    # 5. RAPPORT CSV
    # ========================================================

    fichier = BASE_DIR / "rapport_requetes_complexes.csv"

    champs = [
        "question",
        "resultat",
        "valeurs_attendues",
        "reponse_validee",
        "plan_obtenu",
        "plan_valide",
        "requete_sql",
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

    # ========================================================
    # 6. BILAN
    # ========================================================

    reussis = sum(
        r["resultat"] == "REUSSI"
        for r in rapport
    )

    erreurs_techniques = sum(
        r["resultat"] == "ERREUR TECHNIQUE"
        for r in rapport
    )

    print("\n========== BILAN FINAL ==========")

    print("Questions testées :", len(rapport))
    print("Tests réussis :", reussis)
    print("Tests échoués :", len(rapport) - reussis)
    print("Erreurs techniques :", erreurs_techniques)

    print(
        "Taux de réussite :",
        round(reussis / len(rapport) * 100, 2),
        "%"
    )

    print("Rapport créé :", fichier)


if __name__ == "__main__":
    asyncio.run(main())