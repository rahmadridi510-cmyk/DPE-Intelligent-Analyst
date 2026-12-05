
from pathlib import Path

from tools.analyse import charger_donnees


# ============================================================
# CONFIGURATION
# ============================================================

BASE_DIR = Path(__file__).resolve().parent.parent

FICHIER_PAR_DEFAUT = (
    BASE_DIR / "data" / "dpe_villeurbanne_nettoye.csv"
)


# ============================================================
# VALIDATION DU DATASET
# ============================================================

def valider_dataset(fichier=None):
    """
    Vérifie la qualité d'un dataset CSV ou Excel.

    Les contrôles DPE sont exécutés uniquement
    si la colonne etiquette_dpe existe.
    """

    fichier = Path(fichier) if fichier else FICHIER_PAR_DEFAUT

    df = charger_donnees(fichier)

    print("\n===== VALIDATION DU DATASET =====")

    print("\nFichier :", fichier.name)

    # --------------------------------------------------------
    # 1. Dimensions
    # --------------------------------------------------------

    print("\n1. Dimensions :")

    print("Lignes :", df.shape[0])
    print("Colonnes :", df.shape[1])

    # --------------------------------------------------------
    # 2. Doublons
    # --------------------------------------------------------

    print("\n2. Doublons :")

    print("Nombre :", df.duplicated().sum())

    # --------------------------------------------------------
    # 3. Valeurs manquantes
    # --------------------------------------------------------

    print("\n3. Valeurs manquantes :")

    manquantes = df.isna().sum()
    manquantes = manquantes[manquantes > 0]

    if manquantes.empty:
        print("Aucune valeur manquante.")

    else:
        print(manquantes.to_string())

    # --------------------------------------------------------
    # 4. Valeurs négatives
    # --------------------------------------------------------

    print("\n4. Valeurs négatives :")

    colonnes_numeriques = df.select_dtypes(
        include="number"
    )

    valeurs_negatives_trouvees = False

    for colonne in colonnes_numeriques.columns:

        nombre = int((colonnes_numeriques[colonne] < 0).sum())

        if nombre > 0:

            print(colonne, ":", nombre)

            valeurs_negatives_trouvees = True

    if not valeurs_negatives_trouvees:
        print("Aucune valeur négative.")

    # --------------------------------------------------------
    # 5. Vérifications spécifiques au DPE
    # --------------------------------------------------------

    print("\n5. Vérifications spécifiques au DPE :")

    if "etiquette_dpe" in df.columns:

        print("\nRépartition des classes DPE :")

        repartition = df["etiquette_dpe"].value_counts(
            dropna=False
        )

        print(repartition.to_string())

        # Vérifier les classes DPE non conformes
        classes_valides = list("ABCDEFG")

        classes_invalides = df[
            df["etiquette_dpe"].notna()
            & ~df["etiquette_dpe"].isin(classes_valides)
        ]["etiquette_dpe"].unique()

        if len(classes_invalides) > 0:

            print("\nClasses DPE non reconnues :")

            print(classes_invalides.tolist())

        else:

            print("\nToutes les classes DPE sont reconnues.")

    else:

        print(
            "Dataset non DPE : "
            "aucune vérification spécifique aux classes DPE."
        )

    # --------------------------------------------------------
    # 6. Résumé
    # --------------------------------------------------------

    print("\n===== FIN DE LA VALIDATION =====")

    return {
        "nombre_lignes": int(df.shape[0]),
        "nombre_colonnes": int(df.shape[1]),
        "doublons": int(df.duplicated().sum()),
        "colonnes_manquantes": manquantes.to_dict(),
        "nombre_colonnes_numeriques": len(colonnes_numeriques.columns),
        "dataset_dpe": "etiquette_dpe" in df.columns
    }


# ============================================================
# EXECUTION
# ============================================================

if __name__ == "__main__":

    valider_dataset()
