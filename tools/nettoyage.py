
import pandas as pd
from pathlib import Path


# ============================================================
# CONFIGURATION
# ============================================================

BASE_DIR = Path(__file__).resolve().parent.parent

FICHIER_SOURCE = BASE_DIR / "data" / "dpe_villeurbanne.csv"
FICHIER_NETTOYE = BASE_DIR / "data" / "dpe_villeurbanne_nettoye.csv"


# ============================================================
# 1. CHARGEMENT DYNAMIQUE
# ============================================================

def charger_donnees(fichier=None):
    """Charge un dataset CSV ou Excel."""

    fichier = Path(fichier) if fichier else FICHIER_SOURCE

    if not fichier.is_absolute():
        fichier = BASE_DIR / fichier

    if not fichier.exists():
        raise FileNotFoundError(
            f"Fichier introuvable : {fichier}"
        )

    extension = fichier.suffix.lower()

    if extension == ".csv":
        return pd.read_csv(fichier, low_memory=False)

    elif extension in [".xlsx", ".xls"]:
        return pd.read_excel(fichier)

    else:
        raise ValueError(
            "Format non pris en charge. "
            "Utilisez un fichier CSV, XLSX ou XLS."
        )


# ============================================================
# 2. DIAGNOSTIC
# ============================================================

def diagnostiquer_donnees(df, titre):
    """Affiche un diagnostic simple du dataset."""

    print(f"\n===== {titre} =====")

    print("Nombre de lignes :", len(df))
    print("Nombre de colonnes :", len(df.columns))
    print("Nombre de doublons :", df.duplicated().sum())

    print("\nValeurs manquantes :")

    manquantes = df.isna().sum()
    print(manquantes[manquantes > 0])


# ============================================================
# 3. NETTOYAGE GENERIQUE
# ============================================================

def nettoyer_donnees(df):
    """
    Nettoie un dataset sans dépendre de ses colonnes.

    Les règles spécifiques au DPE sont appliquées
    uniquement lorsque les colonnes correspondantes existent.
    """

    df = df.copy()

    # --------------------------------------------------------
    # Supprimer les lignes entièrement vides
    # --------------------------------------------------------

    df = df.dropna(how="all")

    # --------------------------------------------------------
    # Supprimer les doublons
    # --------------------------------------------------------

    df = df.drop_duplicates()

    # --------------------------------------------------------
    # Nettoyer les espaces dans les colonnes textuelles
    # --------------------------------------------------------

    colonnes_texte = df.select_dtypes(
        include=["object", "str"]
    ).columns

    for colonne in colonnes_texte:

        df[colonne] = df[colonne].apply(
            lambda valeur: (
                valeur.strip()
                if isinstance(valeur, str)
                else valeur
            )
        )

    # --------------------------------------------------------
    # Remplacer les valeurs infinies
    # --------------------------------------------------------

    df = df.replace(
        [float("inf"), float("-inf")],
        pd.NA
    )

    # --------------------------------------------------------
    # REGLES SPECIFIQUES AU DPE
    # --------------------------------------------------------

    # Remplacer les surfaces manquantes par la médiane
    if "surface_habitable_logement" in df.columns:

        df["surface_habitable_logement"] = pd.to_numeric(
            df["surface_habitable_logement"],
            errors="coerce"
        )

        mediane = df["surface_habitable_logement"].median()

        if pd.notna(mediane):
            df["surface_habitable_logement"] = (
                df["surface_habitable_logement"].fillna(mediane)
            )

    # Signaler les informations catégorielles inconnues
    colonnes_dpe = [
        "zone_climatique",
        "type_ventilation"
    ]

    for colonne in colonnes_dpe:

        if colonne in df.columns:
            df[colonne] = df[colonne].fillna("Non renseigné")

    return df


# ============================================================
# 4. SAUVEGARDE DYNAMIQUE
# ============================================================

def sauvegarder_donnees(df, fichier=None):
    """
    Sauvegarde le dataset nettoyé sans écraser le fichier source.

    Si aucun chemin de sortie n'est fourni, un nom est
    généré automatiquement à partir du fichier source.
    """

    if fichier is None:

        source = Path(FICHIER_SOURCE)

        fichier_nettoye = FICHIER_NETTOYE

        if source != FICHIER_SOURCE:
            fichier_nettoye = (
                source.parent /
                f"{source.stem}_nettoye{source.suffix}"
            )

    else:
        fichier_nettoye = Path(fichier)

        if not fichier_nettoye.is_absolute():
            fichier_nettoye = BASE_DIR / fichier_nettoye

    fichier_nettoye.parent.mkdir(
        parents=True,
        exist_ok=True
    )

    extension = fichier_nettoye.suffix.lower()

    if extension == ".csv":

        df.to_csv(
            fichier_nettoye,
            index=False,
            encoding="utf-8-sig"
        )

    elif extension == ".xlsx":

        df.to_excel(
            fichier_nettoye,
            index=False
        )

    elif extension == ".xls":

        # Le format XLS est ancien.
        # On privilégie XLSX pour la sauvegarde.
        fichier_nettoye = fichier_nettoye.with_suffix(".xlsx")

        df.to_excel(
            fichier_nettoye,
            index=False
        )

    else:
        raise ValueError(
            "Format de sauvegarde non pris en charge."
        )

    print("\nFichier nettoyé enregistré :", fichier_nettoye)

    return fichier_nettoye


# ============================================================
# 5. EXECUTION DU NETTOYAGE
# ============================================================

def executer_nettoyage(fichier=None):
    """Exécute le processus complet de nettoyage."""

    fichier = Path(fichier) if fichier else FICHIER_SOURCE

    if not fichier.is_absolute():
        fichier = BASE_DIR / fichier

    df = charger_donnees(fichier)

    diagnostiquer_donnees(
        df,
        "DIAGNOSTIC AVANT NETTOYAGE"
    )

    df_nettoye = nettoyer_donnees(df)

    diagnostiquer_donnees(
        df_nettoye,
        "DIAGNOSTIC APRES NETTOYAGE"
    )

    # Générer automatiquement le chemin de sortie
    extension = fichier.suffix.lower()

    if extension == ".xls":
        extension = ".xlsx"

    fichier_sortie = (
        fichier.parent /
        f"{fichier.stem}_nettoye{extension}"
    )

    sauvegarder_donnees(
        df_nettoye,
        fichier_sortie
    )

    print("\nNettoyage terminé avec succès.")

    return df_nettoye


# ============================================================
# 6. TEST
# ============================================================

if __name__ == "__main__":
    executer_nettoyage()
