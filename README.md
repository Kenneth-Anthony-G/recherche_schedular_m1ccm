# 📅 Work Calendar - Planificateur d'Emploi du Temps Universitaire (SAT / MaxSAT)

> **Cadre académique :**  
> Ce projet est un exercice réalisé dans le cadre du cours de **Découverte de la recherche** (Master 1 Cloud Computing & Mobility - INSSET). Il vise à se familiariser avec la démarche scientifique et l'écriture de documents de recherche autour d'un cas concret d'optimisation sous contraintes.

Application de planification et d'optimisation d'emploi du temps universitaire pour le **Master 1 Cloud Computing & Mobility (CCM)** - INSSET, basée sur une modélisation formelle en logique propositionnelle et résolue par le solveur MaxSAT **RC2** (bibliothèque `python-sat`). L'application dispose d'une interface graphique interactive complète sous **Tkinter**.

---

## 📁 Contenu du Projet

- **`app.py`** : Application principale (moteur de résolution SAT/MaxSAT + interface graphique Tkinter).
- **`doc_schedular_v2.pdf`** : Rapport scientifique détaillé de modélisation du problème.
- **`requirements.txt`** : Liste des dépendances Python requises (`python-sat`).
- **`README.md`** : Guide de démarrage et documentation du projet.

---

## ⚙️ Prérequis

- **Python 3.8+** installé sur votre machine.
- Le module **Tkinter** :
  - *Windows / macOS* : Inclus par défaut avec l'installation standard de Python.
  - *Linux (Debian / Ubuntu)* : `sudo apt install python3-tk` si non présent.

---

## 🚀 Démarrage Rapide

### 1. Cloner ou se positionner dans le dossier

```bash
cd work_calendar
```

### 2. Créer un environnement virtuel (recommandé)

- **Sous Windows (PowerShell) :**
  ```powershell
  python -m venv .venv
  .\.venv\Scripts\Activate.ps1
  ```
  *(Si vous rencontrez une restriction d'exécution de script sous PowerShell, exécutez `Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass` ou activez via `.\.venv\Scripts\activate.bat` en invite de commandes CMD).*

- **Sous Linux / macOS :**
  ```bash
  python3 -m venv .venv
  source .venv/bin/activate
  ```

### 3. Installer les dépendances

```bash
pip install -r requirements.txt
```

### 4. Lancer l'application

```bash
python app.py
```

---

## 🖥️ Fonctionnalités de l'Application

1. **Génération automatisée d'emploi du temps :**
   - Résolution instantanée sous contraintes strictes (non-chevauchement des cours, indisponibilités des salles et enseignants, capacités d'accueil).
   - Optimisation lexicographique multicritère (minimisation des trous/heures creuses pour les étudiants, lissage de la charge journalière, répartition équilibrée de l'occupation des salles).
2. **Interface interactive (Tkinter) :**
   - **Onglet Emploi du Temps** : Grille hebdomadaire colorée avec affichage du créneau, de la matière, de l'enseignant et de la salle assignée, ainsi que les métriques de résolution.
   - **Onglet Paramètres & Matières** : Ajout, modification et suppression de matières, découpage des séances (ex: `2h, 2h` ou `3h`), choix des couleurs et affectation des enseignants.
   - **Onglet Salles & Effectif** : Gestion de la taille de la promotion, capacités des salles et créneaux d'indisponibilité des salles.
   - **Onglet Enseignants** : Grille interactive pour cocher/décocher les disponibilités et indisponibilités de chaque enseignant.
