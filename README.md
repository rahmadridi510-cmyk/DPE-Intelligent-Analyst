

\# DPE Intelligent Analyst



\## Présentation



DPE Intelligent Analyst est une application intelligente d'analyse de données énergétiques basée sur les diagnostics de performance énergétique (DPE) des logements de Villeurbanne.



Elle permet d'explorer les données, de réaliser des analyses statistiques, de créer des visualisations interactives et de poser des questions en langage naturel à un agent intelligent.



\## Objectifs



\- Faciliter l'exploration des données.

\- Automatiser les analyses statistiques.

\- Répondre aux questions en langage naturel.

\- Exécuter des requêtes SQL.

\- Analyser les relations entre les variables.

\- Générer des visualisations interactives.



\## Technologies utilisées



\- Python 3.12

\- Streamlit

\- Pandas

\- DuckDB

\- Plotly

\- FastMCP

\- Ollama

\- Qwen2.5-Coder 3B



\## Architecture



\- `agent/` : logique de l'agent intelligent.

\- `data/` : datasets utilisés.

\- `eda/` : graphiques et explorations.

\- `interface/` : interface Streamlit.

\- `mcp\_server/` : serveur MCP.

\- `tools/` : outils d'analyse, de nettoyage, de validation et de requêtes SQL.



\## Fonctionnalités



\- Exploration et consultation des datasets.

\- Diagnostic des données.

\- Analyses statistiques.

\- Répartition des classes DPE.

\- Analyse des corrélations.

\- Requêtes SQL en langage naturel.

\- Nettoyage des données à la demande.

\- Graphiques et tableaux interactifs.

\- Prise en charge de datasets génériques.



\## Installation



Créer un environnement virtuel :



```bash

python -m venv .venv

```



Activer l'environnement sous Windows :



```powershell

.\\.venv\\Scripts\\Activate.ps1

```



Installer les dépendances :



```bash

pip install -r requirements.txt

```



\## Configuration de l'IA



Installer Ollama depuis https://ollama.com/



Télécharger le modèle :



```bash

ollama pull qwen2.5-coder:3b

```



\## Lancement



Depuis le dossier principal du projet :



```bash

streamlit run interface/app.py

```



L'application sera accessible à l'adresse indiquée par Streamlit, généralement http://localhost:8501.



\## Tests



Tests du dataset DPE :



```bash

python test\_automatique.py

```



Tests du dataset générique :



```bash

python test\_dataset\_generique.py

```



\## Dataset



Le projet utilise les fichiers suivants :



\- `dpe\_villeurbanne.csv` : dataset original.

\- `dpe\_villeurbanne\_nettoye.csv` : dataset nettoyé.



\## Auteur



Projet académique universitaire.



