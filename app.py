import tkinter as tk
from tkinter import ttk, messagebox, colorchooser
import threading
import time
import copy
from pysat.formula import WCNF, IDPool
from pysat.card import CardEnc, EncType
from pysat.examples.rc2 import RC2

# ==============================================================================
# CONSTANTES DE PLANIFICATION
# ==============================================================================
JOURS = ["Lundi", "Mardi", "Mercredi", "Jeudi", "Vendredi"]
MATIN = list(range(0, 8))       # 08h30 - 12h30 (8 créneaux de 30 min)
APREM = list(range(8, 16))      # 13h30 - 17h30 (8 créneaux de 30 min)
CRENEAUX = MATIN + APREM        # 16 créneaux par jour

PERIODES = [
    (0, "Lundi Matin", MATIN),
    (0, "Lundi Après-midi", APREM),
    (1, "Mardi Matin", MATIN),
    (1, "Mardi Après-midi", APREM),
    (2, "Mercredi Matin", MATIN),
    (2, "Mercredi Après-midi", APREM),
    (3, "Jeudi Matin", MATIN),
    (3, "Jeudi Après-midi", APREM),
    (4, "Vendredi Matin", MATIN),
    (4, "Vendredi Après-midi", APREM),
]

def heure_str(t, fin=False):
    idx = t + 1 if fin else t
    mins = (8 * 60 + 30 + idx * 30) if t < 8 else (13 * 60 + 30 + (idx - 8) * 30)
    return f"{mins // 60:02d}h{mins % 60:02d}"

def parser_seances(seances_str):
    """
    Parse une chaîne comme '2h, 2h' ou '3h' ou '4, 4' ou '2.5h' en nombre de demi-heures.
    Exemples acceptés : '2h, 2h', '2h + 2h', '4, 4', '3h', '1.5h'.
    """
    elements = seances_str.replace("+", ",").split(",")
    res = []
    for el in elements:
        txt = el.strip().lower().replace("h", "")
        if not txt:
            continue
        val = float(txt)
        # Si la valeur est <= 8, on suppose que c'est des heures (ex: 2h = 4 demi-heures)
        # Si la valeur est un entier >= 4 et divisible par 2 (ex: 4 demi-heures), on distingue.
        # Règle simple : l'utilisateur saisit en heures (ex: 2, 2.5, 3, 4). On multiplie par 2 pour obtenir les demi-heures.
        demi_h = int(round(val * 2))
        if demi_h > 0:
            res.append(demi_h)
    return res

def format_seances(seances_list):
    """Convertit [4, 4] en '2h, 2h'"""
    return ", ".join([f"{d * 0.5:g}h" for d in seances_list])

# ==============================================================================
# DONNÉES PAR DÉFAUT DU M1 CCM
# ==============================================================================
def get_default_data():
    effectif = 25

    salles = {
        "R1_AmphiA":     {"cap": 40, "indisp": set()},
        "R2_SalleCloud": {"cap": 30, "indisp": set()},
        "R3_LaboReseau": {"cap": 26, "indisp": {(2, t) for t in APREM}}, # Mercredi AM
        "R4_SalleTD":    {"cap": 20, "indisp": set()},                   # Capacité < 25
    }

    indisp_ens = {f"E{i}": set() for i in range(1, 11)}
    indisp_ens["E1"] = {(0, t) for t in APREM}     # Lundi AM
    indisp_ens["E2"] = {(4, t) for t in CRENEAUX}  # Vendredi
    indisp_ens["E4"] = {(2, t) for t in MATIN}     # Mercredi Matin
    indisp_ens["E7"] = {(1, t) for t in APREM}     # Mardi AM

    matieres = [
        {"id": "M1", "nom": "Virtualisation & Conteneurs",  "ens": "E1", "seances": [4, 4], "couleur": "#AED6F1"},
        {"id": "M2", "nom": "Architecture Cloud Native",    "ens": "E2", "seances": [6, 6], "couleur": "#A3E4D7"},
        {"id": "M3", "nom": "Sécurité des Infrastructures", "ens": "E3", "seances": [4, 4], "couleur": "#F9E79F"},
        {"id": "M4", "nom": "Informatique Mobile & IoT",    "ens": "E4", "seances": [4, 4], "couleur": "#FADBD8"},
        {"id": "M5", "nom": "Systèmes Distribués",          "ens": "E5", "seances": [4, 4], "couleur": "#D7BDE2"},
        {"id": "M6", "nom": "Big Data & Stockage",          "ens": "E6", "seances": [6],    "couleur": "#EDBB99"},
        {"id": "M7", "nom": "DevOps & CI/CD",               "ens": "E7", "seances": [6],    "couleur": "#A9DFBF"},
        {"id": "M8", "nom": "Projet Recherche / Anglais",   "ens": "E8", "seances": [4],    "couleur": "#D5D8DC"},
    ]

    return effectif, salles, indisp_ens, matieres

# ==============================================================================
# MOTEUR DE RÉSOLUTION SAT / MAXSAT DYNAMIQUE
# ==============================================================================
def resoudre_edt_dynamique(effectif, salles, indisp_ens, matieres):
    t_start = time.time()
    vpool = IDPool()
    hard_clauses = []

    # 1. Filtrage des salles en fonction de l'effectif
    salles_valides = [r for r, info in salles.items() if info["cap"] >= effectif]
    if not salles_valides:
        return None, None, f"Aucune salle ne peut accueillir l'effectif de {effectif} étudiants (capacité insuffisante)."

    # Collecte de toutes les durées uniques
    all_durees = set()
    total_demi_heures = 0
    for m in matieres:
        for d in m["seances"]:
            all_durees.add(d)
            total_demi_heures += d

    if total_demi_heures > 80:  # 80 demi-heures = 40 heures = 5 jours x 8h
        return None, None, f"Le total des heures demandées ({total_demi_heures * 0.5:.1f}h) dépasse la capacité maximale de la semaine (40h)."

    debuts_valides = {}
    for d in all_durees:
        debuts_valides[d] = [t for t in MATIN if t + d <= 8] + [t for t in APREM if t + d <= 16]

    X = {}
    occ_par_creneau = {(j, t): [] for j in range(5) for t in CRENEAUX}
    occ_par_salle = {r: [] for r in salles_valides}
    occ_par_ens = {(ens, j, t): [] for ens in indisp_ens for j in range(5) for t in CRENEAUX}
    seances_actives = []

    for mat in matieres:
        m_id, ens = mat["id"], mat["ens"]
        ens_indisp_set = indisp_ens.get(ens, set())

        for k, d in enumerate(mat["seances"]):
            x_list = []
            for j in range(5):
                for t0 in debuts_valides.get(d, []):
                    # Contrainte d'indisponibilité enseignant
                    if any((j, t0 + dt) in ens_indisp_set for dt in range(d)):
                        continue
                    for r in salles_valides:
                        # Contrainte d'indisponibilité de la salle
                        if any((j, t0 + dt) in salles[r].get("indisp", set()) for dt in range(d)):
                            continue

                        v = vpool.id(f"X_{m_id}_{k}_{j}_{t0}_{r}")
                        X[(m_id, k, j, t0, r)] = v
                        x_list.append(v)

                        for dt in range(d):
                            occ_par_creneau[(j, t0 + dt)].append(v)
                            occ_par_salle[r].append(v)
                            if (ens, j, t0 + dt) in occ_par_ens:
                                occ_par_ens[(ens, j, t0 + dt)].append(v)

            if len(x_list) > 1:
                hard_clauses.extend(CardEnc.atmost(x_list, bound=1, vpool=vpool, encoding=EncType.seqcounter).clauses)

            act = vpool.id(f"ACT_{m_id}_{k}")
            hard_clauses.append([-act] + x_list)
            for v in x_list:
                hard_clauses.append([-v, act])
            seances_actives.append((act, d, m_id, k))

    # Contrainte de non-chevauchement des cours pour le groupe de promotion
    G = {}
    for j in range(5):
        for t in CRENEAUX:
            lits = occ_par_creneau[(j, t)]
            g_v = vpool.id(f"G_{j}_{t}")
            G[(j, t)] = g_v
            hard_clauses.append([-g_v] + lits)
            for v in lits:
                hard_clauses.append([-v, g_v])
            if len(lits) > 1:
                hard_clauses.extend(CardEnc.atmost(lits, bound=1, vpool=vpool, encoding=EncType.seqcounter).clauses)

    # Contrainte enseignant : un enseignant ne peut pas donner deux cours en même temps
    for key, lits_ens in occ_par_ens.items():
        if len(lits_ens) > 1:
            hard_clauses.extend(CardEnc.atmost(lits_ens, bound=1, vpool=vpool, encoding=EncType.seqcounter).clauses)

    # Encodage des heures creuses intra-demi-journée (A_t, B_t, W_t)
    W_vars = []
    for j in range(5):
        for demi in [MATIN, APREM]:
            A, B = {}, {}
            for i, t in enumerate(demi):
                A[t] = vpool.id(f"A_{j}_{t}")
                if i == 0:
                    hard_clauses.extend([[-A[t], G[(j, t)]], [-G[(j, t)], A[t]]])
                else:
                    prev = A[demi[i - 1]]
                    hard_clauses.extend([[-prev, A[t]], [-G[(j, t)], A[t]], [-A[t], prev, G[(j, t)]]])

            for i in reversed(range(len(demi))):
                t = demi[i]
                B[t] = vpool.id(f"B_{j}_{t}")
                if i == len(demi) - 1:
                    hard_clauses.extend([[-B[t], G[(j, t)]], [-G[(j, t)], B[t]]])
                else:
                    nxt = B[demi[i + 1]]
                    hard_clauses.extend([[-nxt, B[t]], [-G[(j, t)], B[t]], [-B[t], nxt, G[(j, t)]]])

                w = vpool.id(f"W_{j}_{t}")
                W_vars.append(w)
                hard_clauses.extend([
                    [-A[t], -B[t], G[(j, t)], w],
                    [-w, A[t]], [-w, B[t]], [-w, -G[(j, t)]]
                ])

    nb_vars = vpool.top
    nb_clauses = len(hard_clauses)

    # --- Étape 1 : Minimisation des heures creuses ---
    wcnf1 = WCNF()
    wcnf1.extend(hard_clauses)
    for w in W_vars:
        wcnf1.append([-w], weight=1)

    with RC2(wcnf1) as s1:
        sol1 = s1.compute()
        if sol1 is None:
            return None, None, "Contraintes strictes insatisfiables (UNSAT). Les disponibilités ou créneaux sont trop restreints."
        opt_creux = s1.cost

    hard_clauses.extend(CardEnc.atmost(W_vars, bound=opt_creux, vpool=vpool, encoding=EncType.seqcounter).clauses)

    # --- Étape 2 : Respect des volumes horaires ---
    wcnf2 = WCNF()
    wcnf2.extend(hard_clauses)
    for act, d, _, _ in seances_actives:
        wcnf2.append([act], weight=d)

    with RC2(wcnf2) as s2:
        sol2 = s2.compute()
        if sol2 is None:
            return None, None, "Erreur lors de l'optimisation des volumes horaires."
        opt_manque = s2.cost

    if opt_manque == 0:
        for act, _, _, _ in seances_actives:
            hard_clauses.append([act])

    # --- Étape 3 : Équilibrage des salles ---
    wcnf3 = WCNF()
    wcnf3.extend(hard_clauses)
    nb_salles_valides = max(1, len(salles_valides))
    cible_salle = int(total_demi_heures / nb_salles_valides)
    for r in salles_valides:
        lits_r = occ_par_salle[r]
        if not lits_r:
            continue
        z_r = vpool.id(f"Z_{r}")
        wcnf3.append([-z_r] + lits_r)
        for v in lits_r:
            wcnf3.append([-v, z_r])
        wcnf3.append([z_r], weight=50)
        bound_cap = min(len(lits_r), cible_salle + 4)
        if bound_cap > 0 and len(lits_r) > bound_cap:
            wcnf3.extend(CardEnc.atmost(lits_r, bound=bound_cap, vpool=vpool, encoding=EncType.seqcounter).clauses)

    with RC2(wcnf3) as s3:
        sol = s3.compute()
        if sol is None:
            # En cas de difficulté sur l'équilibrage, on se rabat sur la solution précédente
            sol = sol2
        sol = set(sol)

    elapsed = time.time() - t_start

    # Extraction des cours planifiés
    mat_dict = {m["id"]: m for m in matieres}
    planning = []
    charge_salles = {r: 0.0 for r in salles_valides}

    for (m_id, k, j, t0, r), var_id in X.items():
        if var_id in sol:
            d = mat_dict[m_id]["seances"][k]
            charge_salles[r] += d * 0.5
            planning.append({
                "jour": j,
                "t0": t0,
                "duree": d,
                "m_id": m_id,
                "nom": mat_dict[m_id]["nom"],
                "ens": mat_dict[m_id]["ens"],
                "salle": r,
                "couleur": mat_dict[m_id].get("couleur", "#E0E0E0")
            })

    stats = {
        "vars": nb_vars,
        "clauses": nb_clauses,
        "temps": elapsed,
        "creux": opt_creux * 0.5,
        "ecart": opt_manque * 0.5,
        "salles": charge_salles
    }
    return planning, stats, None


# ==============================================================================
# APPLICATION GRAPHIQUE TKINTER MODULAIRE
# ==============================================================================
class AppEDT(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("Générateur & Modélisateur d'Emploi du Temps SAT/MaxSAT")
        self.geometry("1200x780")
        self.minsize(980, 650)
        self.configure(bg="#F4F6F7")

        # Initialisation des données
        eff, s, ind_ens, m = get_default_data()
        self.effectif = eff
        self.salles = copy.deepcopy(s)
        self.indisp_ens = copy.deepcopy(ind_ens)
        self.matieres = copy.deepcopy(m)
        self.planning_actuel = None

        self._configurer_styles()
        self._construire_interface()

    def _configurer_styles(self):
        style = ttk.Style(self)
        try:
            style.theme_use("clam")
        except:
            pass
        style.configure("TNotebook", background="#EAEDED")
        style.configure("TNotebook.Tab", font=("Helvetica", 10, "bold"), padding=[14, 6])
        style.map("TNotebook.Tab", background=[("selected", "#1B4F72")], foreground=[("selected", "white")])
        style.configure("Treeview", font=("Helvetica", 9), rowheight=26)
        style.configure("Treeview.Heading", font=("Helvetica", 9, "bold"))

    def _construire_interface(self):
        # ---------------- 1. BANDEAU SUPÉRIEUR ----------------
        header = tk.Frame(self, bg="#1B4F72", pady=10, padx=16)
        header.pack(fill=tk.X)

        title_box = tk.Frame(header, bg="#1B4F72")
        title_box.pack(side=tk.LEFT)

        tk.Label(
            title_box,
            text="Générateur d'Emploi du Temps SAT / MaxSAT",
            font=("Helvetica", 14, "bold"),
            fg="white",
            bg="#1B4F72"
        ).pack(anchor=tk.W)

        tk.Label(
            title_box,
            text="Master 1 Informatique — Recherche Opérationnelle & Logique Propositionnelle",
            font=("Helvetica", 9),
            fg="#D4E6F1",
            bg="#1B4F72"
        ).pack(anchor=tk.W)

        actions_box = tk.Frame(header, bg="#1B4F72")
        actions_box.pack(side=tk.RIGHT)

        # Contrôle rapide de l'effectif
        tk.Label(actions_box, text="Effectif promo :", font=("Helvetica", 10, "bold"), fg="white", bg="#1B4F72").pack(side=tk.LEFT, padx=(0, 5))
        self.var_effectif = tk.IntVar(value=self.effectif)
        self.sp_effectif = tk.Spinbox(actions_box, from_=1, to=150, width=4, textvariable=self.var_effectif, font=("Helvetica", 10, "bold"), command=self._maj_effectif)
        self.sp_effectif.pack(side=tk.LEFT, padx=(0, 15))
        self.sp_effectif.bind("<FocusOut>", lambda e: self._maj_effectif())
        self.sp_effectif.bind("<Return>", lambda e: self._maj_effectif())

        btn_reset = tk.Button(
            actions_box,
            text="🔄 Réinitialiser données M1",
            font=("Helvetica", 9, "bold"),
            bg="#5D6D7E",
            fg="white",
            activebackground="#34495E",
            activeforeground="white",
            relief=tk.FLAT,
            padx=10,
            pady=5,
            cursor="hand2",
            command=self.reinitialiser_donnees
        )
        btn_reset.pack(side=tk.LEFT, padx=(0, 10))

        self.btn_generer = tk.Button(
            actions_box,
            text="▶ Générer l'emploi du temps",
            font=("Helvetica", 11, "bold"),
            bg="#27AE60",
            fg="white",
            activebackground="#1E8449",
            activeforeground="white",
            relief=tk.FLAT,
            padx=16,
            pady=6,
            cursor="hand2",
            command=self.lancer_generation
        )
        self.btn_generer.pack(side=tk.LEFT)

        # ---------------- 2. SYSTÈME D'ONGLETS ----------------
        self.notebook = ttk.Notebook(self)
        self.notebook.pack(fill=tk.BOTH, expand=True, padx=10, pady=8)

        # Onglet 1 : Grille Emploi du Temps
        self.tab_grille = tk.Frame(self.notebook, bg="#F4F6F7")
        self.notebook.add(self.tab_grille, text="  📅 Emploi du Temps  ")
        self._construire_onglet_grille()

        # Onglet 2 : Gestion des Matières
        self.tab_matieres = tk.Frame(self.notebook, bg="#F4F6F7")
        self.notebook.add(self.tab_matieres, text="  📚 Matières & Séances  ")
        self._construire_onglet_matieres()

        # Onglet 3 : Gestion des Salles
        self.tab_salles = tk.Frame(self.notebook, bg="#F4F6F7")
        self.notebook.add(self.tab_salles, text="  🏫 Salles & Capacités  ")
        self._construire_onglet_salles()

        # Onglet 4 : Gestion des Enseignants
        self.tab_ens = tk.Frame(self.notebook, bg="#F4F6F7")
        self.notebook.add(self.tab_ens, text="  👨‍🏫 Enseignants & Disponibilités  ")
        self._construire_onglet_enseignants()

    def _maj_effectif(self):
        try:
            self.effectif = self.var_effectif.get()
            self._rafraichir_tree_salles()
        except:
            pass

    # ==========================================================================
    # ONGLET 1 : GRILLE VISUELLE & STATS
    # ==========================================================================
    def _construire_onglet_grille(self):
        self.frame_stats = tk.Frame(self.tab_grille, bg="#EBF5FB", pady=6, padx=15, bd=1, relief=tk.SOLID)
        self.frame_stats.pack(fill=tk.X, padx=10, pady=(8, 4))

        self.lbl_stats = tk.Label(
            self.frame_stats,
            text=f"Configuration active : {self.effectif} étudiants | {len(self.salles)} salles | {len(self.indisp_ens)} enseignants | {len(self.matieres)} matières. Cliquez sur 'Générer'.",
            font=("Helvetica", 9, "bold"),
            fg="#154360",
            bg="#EBF5FB",
            justify=tk.LEFT
        )
        self.lbl_stats.pack(anchor=tk.W)

        container = tk.Frame(self.tab_grille, bg="#F4F6F7")
        container.pack(fill=tk.BOTH, expand=True, padx=10, pady=6)

        self.canvas = tk.Canvas(container, bg="white", highlightthickness=1, highlightbackground="#BDC3C7")
        self.canvas.pack(fill=tk.BOTH, expand=True)
        self.canvas.bind("<Configure>", lambda e: self.dessiner_grille())

    def dessiner_grille(self):
        self.canvas.delete("all")
        w = self.canvas.winfo_width()
        h = self.canvas.winfo_height()
        if w < 100 or h < 100:
            return

        marge_gauche = 85
        marge_haut = 36
        largeur_col = (w - marge_gauche - 10) / 5
        hauteur_ligne = (h - marge_haut - 10) / 17

        # En-têtes des jours
        for j, jour in enumerate(JOURS):
            x1 = marge_gauche + j * largeur_col
            x2 = x1 + largeur_col
            self.canvas.create_rectangle(x1, 4, x2, marge_haut, fill="#2C3E50", outline="white")
            self.canvas.create_text((x1 + x2) / 2, (4 + marge_haut) / 2, text=jour, fill="white", font=("Helvetica", 10, "bold"))

        # Lignes horaires
        for row in range(17):
            y1 = marge_haut + row * hauteur_ligne
            y2 = y1 + hauteur_ligne

            if row == 8:
                # Pause méridienne
                self.canvas.create_rectangle(5, y1, w - 10, y2, fill="#EAEDED", outline="#BDC3C7")
                self.canvas.create_text(marge_gauche / 2, (y1 + y2) / 2, text="12h30", font=("Helvetica", 8, "bold"), fill="#5D6D7E")
                self.canvas.create_text((marge_gauche + w - 10) / 2, (y1 + y2) / 2, text="PAUSE DÉJEUNER (12h30 – 13h30)", font=("Helvetica", 9, "italic"), fill="#5D6D7E")
            else:
                t_idx = row if row < 8 else row - 1
                self.canvas.create_text(marge_gauche / 2, y1 + 7, text=heure_str(t_idx, fin=False), font=("Helvetica", 8), fill="#566573")
                for j in range(5):
                    x1 = marge_gauche + j * largeur_col
                    x2 = x1 + largeur_col
                    self.canvas.create_rectangle(x1, y1, x2, y2, fill="white", outline="#F2F4F4")

        # Dessiner les cours si solution disponible
        if self.planning_actuel:
            for cours in self.planning_actuel:
                j = cours["jour"]
                t0 = cours["t0"]
                d = cours["duree"]

                row_start = t0 if t0 < 8 else t0 + 1
                row_end = row_start + d

                x1 = marge_gauche + j * largeur_col + 2
                x2 = marge_gauche + (j + 1) * largeur_col - 2
                y1 = marge_haut + row_start * hauteur_ligne + 2
                y2 = marge_haut + row_end * hauteur_ligne - 2

                self.canvas.create_rectangle(x1, y1, x2, y2, fill=cours["couleur"], outline="#1B4F72", width=1.5)

                deb_s = heure_str(t0, fin=False)
                fin_s = heure_str(t0 + d - 1, fin=True)
                txt = f"[{cours['m_id']}] {cours['nom']}\n{deb_s} - {fin_s} ({d * 0.5:.1f}h)\nEns: {cours['ens']} | Salle: {cours['salle']}"

                self.canvas.create_text(
                    (x1 + x2) / 2,
                    (y1 + y2) / 2,
                    text=txt,
                    font=("Helvetica", 8, "bold"),
                    fill="#1A252F",
                    width=largeur_col - 10,
                    justify=tk.CENTER
                )

    # ==========================================================================
    # ONGLET 2 : GESTION DES MATIÈRES
    # ==========================================================================
    def _construire_onglet_matieres(self):
        pane = tk.PanedWindow(self.tab_matieres, orient=tk.HORIZONTAL, bg="#F4F6F7", sashrelief=tk.RAISED)
        pane.pack(fill=tk.BOTH, expand=True, padx=10, pady=10)

        # --- Partie Gauche : Tableau Treeview ---
        frame_table = tk.Frame(pane, bg="white", bd=1, relief=tk.SOLID)
        pane.add(frame_table, minsize=500)

        cols = ("id", "nom", "ens", "seances", "heures", "couleur")
        self.tree_mat = ttk.Treeview(frame_table, columns=cols, show="headings", selectmode="browse")
        self.tree_mat.heading("id", text="Code")
        self.tree_mat.heading("nom", text="Intitulé du Cours")
        self.tree_mat.heading("ens", text="Enseignant")
        self.tree_mat.heading("seances", text="Séances")
        self.tree_mat.heading("heures", text="Total (h)")
        self.tree_mat.heading("couleur", text="Couleur")

        self.tree_mat.column("id", width=60, anchor=tk.CENTER)
        self.tree_mat.column("nom", width=220, anchor=tk.W)
        self.tree_mat.column("ens", width=80, anchor=tk.CENTER)
        self.tree_mat.column("seances", width=120, anchor=tk.CENTER)
        self.tree_mat.column("heures", width=70, anchor=tk.CENTER)
        self.tree_mat.column("couleur", width=70, anchor=tk.CENTER)

        scroll_y = ttk.Scrollbar(frame_table, orient=tk.VERTICAL, command=self.tree_mat.yview)
        self.tree_mat.configure(yscrollcommand=scroll_y.set)
        self.tree_mat.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        scroll_y.pack(side=tk.RIGHT, fill=tk.Y)

        self.tree_mat.bind("<<TreeviewSelect>>", self._on_select_matiere)

        # --- Partie Droite : Formulaire d'édition ---
        frame_form = tk.Frame(pane, bg="#EAEDED", padx=15, pady=15, bd=1, relief=tk.SOLID)
        pane.add(frame_form, minsize=380)

        tk.Label(frame_form, text="Édition d'une matière", font=("Helvetica", 12, "bold"), bg="#EAEDED", fg="#1B4F72").pack(anchor=tk.W, pady=(0, 10))

        # ID
        f_id = tk.Frame(frame_form, bg="#EAEDED")
        f_id.pack(fill=tk.X, pady=4)
        tk.Label(f_id, text="Code (ID) :", width=14, anchor=tk.W, bg="#EAEDED").pack(side=tk.LEFT)
        self.entry_m_id = tk.Entry(f_id, font=("Helvetica", 10))
        self.entry_m_id.pack(side=tk.LEFT, fill=tk.X, expand=True)

        # Nom
        f_nom = tk.Frame(frame_form, bg="#EAEDED")
        f_nom.pack(fill=tk.X, pady=4)
        tk.Label(f_nom, text="Intitulé :", width=14, anchor=tk.W, bg="#EAEDED").pack(side=tk.LEFT)
        self.entry_m_nom = tk.Entry(f_nom, font=("Helvetica", 10))
        self.entry_m_nom.pack(side=tk.LEFT, fill=tk.X, expand=True)

        # Enseignant
        f_ens = tk.Frame(frame_form, bg="#EAEDED")
        f_ens.pack(fill=tk.X, pady=4)
        tk.Label(f_ens, text="Enseignant :", width=14, anchor=tk.W, bg="#EAEDED").pack(side=tk.LEFT)
        self.cb_m_ens = ttk.Combobox(f_ens, values=list(self.indisp_ens.keys()), state="readonly")
        self.cb_m_ens.pack(side=tk.LEFT, fill=tk.X, expand=True)

        # Séances
        f_sec = tk.Frame(frame_form, bg="#EAEDED")
        f_sec.pack(fill=tk.X, pady=4)
        tk.Label(f_sec, text="Séances :", width=14, anchor=tk.W, bg="#EAEDED").pack(side=tk.LEFT)
        self.entry_m_sec = tk.Entry(f_sec, font=("Helvetica", 10))
        self.entry_m_sec.pack(side=tk.LEFT, fill=tk.X, expand=True)
        tk.Label(frame_form, text="Exemples : '2h, 2h' (deux blocs de 2h) ou '3h' ou '4h'", font=("Helvetica", 8, "italic"), fg="#5D6D7E", bg="#EAEDED").pack(anchor=tk.W, padx=(110, 0))

        # Couleur
        f_col = tk.Frame(frame_form, bg="#EAEDED")
        f_col.pack(fill=tk.X, pady=8)
        tk.Label(f_col, text="Couleur :", width=14, anchor=tk.W, bg="#EAEDED").pack(side=tk.LEFT)
        self.lbl_swatch = tk.Label(f_col, text="      ", bg="#AED6F1", relief=tk.SOLID, bd=1)
        self.lbl_swatch.pack(side=tk.LEFT, padx=(0, 10))
        self.current_m_color = "#AED6F1"
        btn_pick_color = tk.Button(f_col, text="Choisir...", command=self._choisir_couleur)
        btn_pick_color.pack(side=tk.LEFT)

        # Boutons d'action
        f_btns = tk.Frame(frame_form, bg="#EAEDED")
        f_btns.pack(fill=tk.X, pady=15)

        btn_ajouter = tk.Button(f_btns, text="➕ Ajouter", bg="#28B463", fg="white", font=("Helvetica", 9, "bold"), relief=tk.FLAT, padx=8, pady=4, command=self._ajouter_matiere)
        btn_ajouter.pack(side=tk.LEFT, padx=3)

        btn_modifier = tk.Button(f_btns, text="💾 Enregistrer", bg="#2980B9", fg="white", font=("Helvetica", 9, "bold"), relief=tk.FLAT, padx=8, pady=4, command=self._modifier_matiere)
        btn_modifier.pack(side=tk.LEFT, padx=3)

        btn_supprimer = tk.Button(f_btns, text="❌ Supprimer", bg="#C0392B", fg="white", font=("Helvetica", 9, "bold"), relief=tk.FLAT, padx=8, pady=4, command=self._supprimer_matiere)
        btn_supprimer.pack(side=tk.LEFT, padx=3)

        btn_vider = tk.Button(f_btns, text="Nouveau", bg="#7F8C8D", fg="white", font=("Helvetica", 9), relief=tk.FLAT, padx=8, pady=4, command=self._nouveau_form_matiere)
        btn_vider.pack(side=tk.RIGHT, padx=3)

        self._rafraichir_tree_matieres()

    def _choisir_couleur(self):
        c = colorchooser.askcolor(initialcolor=self.current_m_color)[1]
        if c:
            self.current_m_color = c
            self.lbl_swatch.config(bg=c)

    def _rafraichir_tree_matieres(self):
        self.tree_mat.delete(*self.tree_mat.get_children())
        for m in self.matieres:
            h = sum(m["seances"]) * 0.5
            sec_str = format_seances(m["seances"])
            self.tree_mat.insert("", tk.END, iid=m["id"], values=(m["id"], m["nom"], m["ens"], sec_str, f"{h:g}h", m.get("couleur", "#E0E0E0")))

    def _on_select_matiere(self, event):
        sel = self.tree_mat.selection()
        if not sel:
            return
        m_id = sel[0]
        m = next((item for item in self.matieres if item["id"] == m_id), None)
        if not m:
            return

        self.entry_m_id.delete(0, tk.END)
        self.entry_m_id.insert(0, m["id"])
        self.entry_m_nom.delete(0, tk.END)
        self.entry_m_nom.insert(0, m["nom"])
        self.cb_m_ens.set(m["ens"])
        self.entry_m_sec.delete(0, tk.END)
        self.entry_m_sec.insert(0, format_seances(m["seances"]))
        self.current_m_color = m.get("couleur", "#AED6F1")
        self.lbl_swatch.config(bg=self.current_m_color)

    def _nouveau_form_matiere(self):
        self.tree_mat.selection_remove(self.tree_mat.selection())
        self.entry_m_id.delete(0, tk.END)
        self.entry_m_nom.delete(0, tk.END)
        self.entry_m_sec.delete(0, tk.END)
        if self.cb_m_ens["values"]:
            self.cb_m_ens.current(0)
        self.current_m_color = "#AED6F1"
        self.lbl_swatch.config(bg=self.current_m_color)

    def _ajouter_matiere(self):
        m_id = self.entry_m_id.get().strip()
        nom = self.entry_m_nom.get().strip()
        ens = self.cb_m_ens.get().strip()
        sec_str = self.entry_m_sec.get().strip()

        if not m_id or not nom or not ens or not sec_str:
            messagebox.showwarning("Champs manquants", "Veuillez remplir tous les champs de la matière.")
            return

        if any(m["id"] == m_id for m in self.matieres):
            messagebox.showwarning("Doublon", f"Le code {m_id} existe déjà.")
            return

        seances = parser_seances(sec_str)
        if not seances:
            messagebox.showwarning("Format invalide", "Veuillez préciser une durée de séance valide (ex: '2h, 2h' ou '3h').")
            return

        self.matieres.append({
            "id": m_id,
            "nom": nom,
            "ens": ens,
            "seances": seances,
            "couleur": self.current_m_color
        })
        self._rafraichir_tree_matieres()
        self._maj_lbl_stats_pre()

    def _modifier_matiere(self):
        sel = self.tree_mat.selection()
        if not sel:
            messagebox.showinfo("Sélection", "Sélectionnez une matière à modifier dans la liste.")
            return
        m_id_sel = sel[0]
        m = next((item for item in self.matieres if item["id"] == m_id_sel), None)
        if not m:
            return

        new_id = self.entry_m_id.get().strip()
        new_nom = self.entry_m_nom.get().strip()
        new_ens = self.cb_m_ens.get().strip()
        new_sec_str = self.entry_m_sec.get().strip()

        if not new_id or not new_nom or not new_ens or not new_sec_str:
            messagebox.showwarning("Champs manquants", "Veuillez remplir tous les champs.")
            return

        seances = parser_seances(new_sec_str)
        if not seances:
            messagebox.showwarning("Format invalide", "Veuillez préciser une durée de séance valide (ex: '2h, 2h').")
            return

        m["id"] = new_id
        m["nom"] = new_nom
        m["ens"] = new_ens
        m["seances"] = seances
        m["couleur"] = self.current_m_color

        self._rafraichir_tree_matieres()
        self._maj_lbl_stats_pre()

    def _supprimer_matiere(self):
        sel = self.tree_mat.selection()
        if not sel:
            return
        m_id = sel[0]
        if messagebox.askyesno("Suppression", f"Supprimer la matière {m_id} ?"):
            self.matieres = [m for m in self.matieres if m["id"] != m_id]
            self._rafraichir_tree_matieres()
            self._nouveau_form_matiere()
            self._maj_lbl_stats_pre()

    # ==========================================================================
    # ONGLET 3 : GESTION DES SALLES
    # ==========================================================================
    def _construire_onglet_salles(self):
        pane = tk.PanedWindow(self.tab_salles, orient=tk.HORIZONTAL, bg="#F4F6F7", sashrelief=tk.RAISED)
        pane.pack(fill=tk.BOTH, expand=True, padx=10, pady=10)

        # Tableau des salles
        frame_table = tk.Frame(pane, bg="white", bd=1, relief=tk.SOLID)
        pane.add(frame_table, minsize=460)

        cols = ("nom", "cap", "statut", "indisp")
        self.tree_salles = ttk.Treeview(frame_table, columns=cols, show="headings", selectmode="browse")
        self.tree_salles.heading("nom", text="Nom de Salle")
        self.tree_salles.heading("cap", text="Capacité")
        self.tree_salles.heading("statut", text="Statut (vs promo)")
        self.tree_salles.heading("indisp", text="Indisponibilités")

        self.tree_salles.column("nom", width=140, anchor=tk.W)
        self.tree_salles.column("cap", width=70, anchor=tk.CENTER)
        self.tree_salles.column("statut", width=120, anchor=tk.CENTER)
        self.tree_salles.column("indisp", width=180, anchor=tk.W)

        scroll_y = ttk.Scrollbar(frame_table, orient=tk.VERTICAL, command=self.tree_salles.yview)
        self.tree_salles.configure(yscrollcommand=scroll_y.set)
        self.tree_salles.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        scroll_y.pack(side=tk.RIGHT, fill=tk.Y)

        self.tree_salles.bind("<<TreeviewSelect>>", self._on_select_salle)

        # Formulaire Salle
        frame_form = tk.Frame(pane, bg="#EAEDED", padx=15, pady=15, bd=1, relief=tk.SOLID)
        pane.add(frame_form, minsize=420)

        tk.Label(frame_form, text="Édition d'une salle", font=("Helvetica", 12, "bold"), bg="#EAEDED", fg="#1B4F72").pack(anchor=tk.W, pady=(0, 10))

        f_nom = tk.Frame(frame_form, bg="#EAEDED")
        f_nom.pack(fill=tk.X, pady=4)
        tk.Label(f_nom, text="Nom de salle :", width=14, anchor=tk.W, bg="#EAEDED").pack(side=tk.LEFT)
        self.entry_s_nom = tk.Entry(f_nom, font=("Helvetica", 10))
        self.entry_s_nom.pack(side=tk.LEFT, fill=tk.X, expand=True)

        f_cap = tk.Frame(frame_form, bg="#EAEDED")
        f_cap.pack(fill=tk.X, pady=4)
        tk.Label(f_cap, text="Capacité :", width=14, anchor=tk.W, bg="#EAEDED").pack(side=tk.LEFT)
        self.var_s_cap = tk.IntVar(value=30)
        self.sp_s_cap = tk.Spinbox(f_cap, from_=1, to=500, textvariable=self.var_s_cap, width=6, font=("Helvetica", 10))
        self.sp_s_cap.pack(side=tk.LEFT)

        # Matrice des indisponibilités de la salle
        tk.Label(frame_form, text="Créneaux d'indisponibilité (cocher si fermée) :", font=("Helvetica", 9, "bold"), bg="#EAEDED", fg="#1B4F72").pack(anchor=tk.W, pady=(12, 4))

        frame_grid_s = tk.Frame(frame_form, bg="white", bd=1, relief=tk.SOLID, padx=6, pady=6)
        frame_grid_s.pack(fill=tk.BOTH, expand=True, pady=4)

        self.salle_check_vars = []
        for i, (j_idx, label, creneaux_demi) in enumerate(PERIODES):
            var = tk.BooleanVar(value=False)
            self.salle_check_vars.append((j_idx, creneaux_demi, var))
            cb = tk.Checkbutton(frame_grid_s, text=label, variable=var, bg="white", activebackground="white", font=("Helvetica", 8))
            row = i % 5
            col = i // 5
            cb.grid(row=row, column=col, sticky="w", padx=6, pady=2)

        # Boutons
        f_btns = tk.Frame(frame_form, bg="#EAEDED")
        f_btns.pack(fill=tk.X, pady=12)

        tk.Button(f_btns, text="➕ Ajouter salle", bg="#28B463", fg="white", font=("Helvetica", 9, "bold"), relief=tk.FLAT, padx=8, pady=4, command=self._ajouter_salle).pack(side=tk.LEFT, padx=3)
        tk.Button(f_btns, text="💾 Enregistrer", bg="#2980B9", fg="white", font=("Helvetica", 9, "bold"), relief=tk.FLAT, padx=8, pady=4, command=self._modifier_salle).pack(side=tk.LEFT, padx=3)
        tk.Button(f_btns, text="❌ Supprimer", bg="#C0392B", fg="white", font=("Helvetica", 9, "bold"), relief=tk.FLAT, padx=8, pady=4, command=self._supprimer_salle).pack(side=tk.LEFT, padx=3)

        self._rafraichir_tree_salles()

    def _format_indisp_summary(self, indisp_set):
        if not indisp_set:
            return "Aucune (dispo 100%)"
        res = []
        for j_idx, label, creneaux_demi in PERIODES:
            if all((j_idx, t) in indisp_set for t in creneaux_demi):
                court = label.replace(" Après-midi", " AM").replace(" Matin", " Mat")
                res.append(court)
        return ", ".join(res) if res else f"{len(indisp_set)} créneaux"

    def _rafraichir_tree_salles(self):
        self.tree_salles.delete(*self.tree_salles.get_children())
        for r_name, info in self.salles.items():
            cap = info["cap"]
            valide = cap >= self.effectif
            statut = "✅ Compatible" if valide else f"❌ Trop petite (<{self.effectif})"
            indisp_str = self._format_indisp_summary(info.get("indisp", set()))
            self.tree_salles.insert("", tk.END, iid=r_name, values=(r_name, cap, statut, indisp_str))

    def _on_select_salle(self, event):
        sel = self.tree_salles.selection()
        if not sel:
            return
        r_name = sel[0]
        info = self.salles.get(r_name)
        if not info:
            return

        self.entry_s_nom.delete(0, tk.END)
        self.entry_s_nom.insert(0, r_name)
        self.var_s_cap.set(info["cap"])

        cur_indisp = info.get("indisp", set())
        for j_idx, creneaux_demi, var in self.salle_check_vars:
            is_indisp = all((j_idx, t) in cur_indisp for t in creneaux_demi)
            var.set(is_indisp)

    def _ajouter_salle(self):
        nom = self.entry_s_nom.get().strip()
        if not nom:
            messagebox.showwarning("Nom manquant", "Veuillez saisir un nom pour la salle.")
            return
        if nom in self.salles:
            messagebox.showwarning("Doublon", f"La salle {nom} existe déjà.")
            return

        indisp = set()
        for j_idx, creneaux_demi, var in self.salle_check_vars:
            if var.get():
                for t in creneaux_demi:
                    indisp.add((j_idx, t))

        self.salles[nom] = {
            "cap": self.var_s_cap.get(),
            "indisp": indisp
        }
        self._rafraichir_tree_salles()
        self._maj_lbl_stats_pre()

    def _modifier_salle(self):
        sel = self.tree_salles.selection()
        if not sel:
            messagebox.showinfo("Sélection", "Sélectionnez une salle à modifier.")
            return
        old_nom = sel[0]
        new_nom = self.entry_s_nom.get().strip()
        if not new_nom:
            return

        indisp = set()
        for j_idx, creneaux_demi, var in self.salle_check_vars:
            if var.get():
                for t in creneaux_demi:
                    indisp.add((j_idx, t))

        if new_nom != old_nom:
            del self.salles[old_nom]

        self.salles[new_nom] = {
            "cap": self.var_s_cap.get(),
            "indisp": indisp
        }
        self._rafraichir_tree_salles()
        self._maj_lbl_stats_pre()

    def _supprimer_salle(self):
        sel = self.tree_salles.selection()
        if not sel:
            return
        r_name = sel[0]
        if messagebox.askyesno("Suppression", f"Supprimer la salle {r_name} ?"):
            del self.salles[r_name]
            self._rafraichir_tree_salles()
            self._maj_lbl_stats_pre()

    # ==========================================================================
    # ONGLET 4 : GESTION DES ENSEIGNANTS & DISPONIBILITÉS
    # ==========================================================================
    def _construire_onglet_enseignants(self):
        pane = tk.PanedWindow(self.tab_ens, orient=tk.HORIZONTAL, bg="#F4F6F7", sashrelief=tk.RAISED)
        pane.pack(fill=tk.BOTH, expand=True, padx=10, pady=10)

        # Tableau des enseignants
        frame_list = tk.Frame(pane, bg="white", bd=1, relief=tk.SOLID)
        pane.add(frame_list, minsize=420)

        cols = ("ens", "cours", "indisp")
        self.tree_ens = ttk.Treeview(frame_list, columns=cols, show="headings", selectmode="browse")
        self.tree_ens.heading("ens", text="Enseignant")
        self.tree_ens.heading("cours", text="Cours assignés")
        self.tree_ens.heading("indisp", text="Indisponibilités")

        self.tree_ens.column("ens", width=90, anchor=tk.CENTER)
        self.tree_ens.column("cours", width=140, anchor=tk.W)
        self.tree_ens.column("indisp", width=180, anchor=tk.W)

        scroll_y = ttk.Scrollbar(frame_list, orient=tk.VERTICAL, command=self.tree_ens.yview)
        self.tree_ens.configure(yscrollcommand=scroll_y.set)
        self.tree_ens.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        scroll_y.pack(side=tk.RIGHT, fill=tk.Y)

        self.tree_ens.bind("<<TreeviewSelect>>", self._on_select_enseignant)

        # Formulaire Enseignant
        frame_form = tk.Frame(pane, bg="#EAEDED", padx=15, pady=15, bd=1, relief=tk.SOLID)
        pane.add(frame_form, minsize=440)

        tk.Label(frame_form, text="Disponibilités de l'enseignant", font=("Helvetica", 12, "bold"), bg="#EAEDED", fg="#1B4F72").pack(anchor=tk.W, pady=(0, 10))

        f_id = tk.Frame(frame_form, bg="#EAEDED")
        f_id.pack(fill=tk.X, pady=4)
        tk.Label(f_id, text="Identifiant / Nom :", width=16, anchor=tk.W, bg="#EAEDED").pack(side=tk.LEFT)
        self.entry_ens_id = tk.Entry(f_id, font=("Helvetica", 10))
        self.entry_ens_id.pack(side=tk.LEFT, fill=tk.X, expand=True)

        tk.Label(frame_form, text="Cochez les demi-journées où l'enseignant est INDISPONIBLE :", font=("Helvetica", 9, "bold"), bg="#EAEDED", fg="#1B4F72").pack(anchor=tk.W, pady=(12, 4))

        frame_grid_e = tk.Frame(frame_form, bg="white", bd=1, relief=tk.SOLID, padx=6, pady=6)
        frame_grid_e.pack(fill=tk.BOTH, expand=True, pady=4)

        self.ens_check_vars = []
        for i, (j_idx, label, creneaux_demi) in enumerate(PERIODES):
            var = tk.BooleanVar(value=False)
            self.ens_check_vars.append((j_idx, creneaux_demi, var))
            cb = tk.Checkbutton(frame_grid_e, text=label, variable=var, bg="white", activebackground="white", font=("Helvetica", 8))
            row = i % 5
            col = i // 5
            cb.grid(row=row, column=col, sticky="w", padx=6, pady=2)

        # Boutons
        f_btns = tk.Frame(frame_form, bg="#EAEDED")
        f_btns.pack(fill=tk.X, pady=12)

        tk.Button(f_btns, text="➕ Ajouter enseignant", bg="#28B463", fg="white", font=("Helvetica", 9, "bold"), relief=tk.FLAT, padx=8, pady=4, command=self._ajouter_enseignant).pack(side=tk.LEFT, padx=3)
        tk.Button(f_btns, text="💾 Enregistrer indisponibilités", bg="#2980B9", fg="white", font=("Helvetica", 9, "bold"), relief=tk.FLAT, padx=8, pady=4, command=self._modifier_enseignant).pack(side=tk.LEFT, padx=3)
        tk.Button(f_btns, text="❌ Supprimer", bg="#C0392B", fg="white", font=("Helvetica", 9, "bold"), relief=tk.FLAT, padx=8, pady=4, command=self._supprimer_enseignant).pack(side=tk.LEFT, padx=3)

        self._rafraichir_tree_enseignants()

    def _rafraichir_tree_enseignants(self):
        self.tree_ens.delete(*self.tree_ens.get_children())
        for ens_id, indisp_set in sorted(self.indisp_ens.items()):
            cours_lies = [m["id"] for m in self.matieres if m["ens"] == ens_id]
            cours_str = ", ".join(cours_lies) if cours_lies else "—"
            indisp_str = self._format_indisp_summary(indisp_set)
            self.tree_ens.insert("", tk.END, iid=ens_id, values=(ens_id, cours_str, indisp_str))

        # Mise à jour de la liste déroulante des enseignants dans l'onglet Matières
        ens_list = list(sorted(self.indisp_ens.keys()))
        if hasattr(self, "cb_m_ens"):
            self.cb_m_ens["values"] = ens_list

    def _on_select_enseignant(self, event):
        sel = self.tree_ens.selection()
        if not sel:
            return
        ens_id = sel[0]
        self.entry_ens_id.delete(0, tk.END)
        self.entry_ens_id.insert(0, ens_id)

        cur_indisp = self.indisp_ens.get(ens_id, set())
        for j_idx, creneaux_demi, var in self.ens_check_vars:
            is_indisp = all((j_idx, t) in cur_indisp for t in creneaux_demi)
            var.set(is_indisp)

    def _ajouter_enseignant(self):
        ens_id = self.entry_ens_id.get().strip()
        if not ens_id:
            messagebox.showwarning("Nom manquant", "Veuillez saisir un identifiant d'enseignant.")
            return
        if ens_id in self.indisp_ens:
            messagebox.showwarning("Doublon", f"L'enseignant {ens_id} existe déjà.")
            return

        indisp = set()
        for j_idx, creneaux_demi, var in self.ens_check_vars:
            if var.get():
                for t in creneaux_demi:
                    indisp.add((j_idx, t))

        self.indisp_ens[ens_id] = indisp
        self._rafraichir_tree_enseignants()
        self._maj_lbl_stats_pre()

    def _modifier_enseignant(self):
        sel = self.tree_ens.selection()
        if not sel:
            messagebox.showinfo("Sélection", "Sélectionnez un enseignant à modifier.")
            return
        old_id = sel[0]
        new_id = self.entry_ens_id.get().strip()
        if not new_id:
            return

        indisp = set()
        for j_idx, creneaux_demi, var in self.ens_check_vars:
            if var.get():
                for t in creneaux_demi:
                    indisp.add((j_idx, t))

        if new_id != old_id:
            del self.indisp_ens[old_id]
            # Mettre à jour les cours associés
            for m in self.matieres:
                if m["ens"] == old_id:
                    m["ens"] = new_id

        self.indisp_ens[new_id] = indisp
        self._rafraichir_tree_enseignants()
        self._rafraichir_tree_matieres()
        self._maj_lbl_stats_pre()

    def _supprimer_enseignant(self):
        sel = self.tree_ens.selection()
        if not sel:
            return
        ens_id = sel[0]
        lies = [m["id"] for m in self.matieres if m["ens"] == ens_id]
        if lies:
            messagebox.showerror("Impossible", f"L'enseignant {ens_id} dispense des cours ({', '.join(lies)}). Réassignez d'abord ses cours.")
            return

        if messagebox.askyesno("Suppression", f"Supprimer l'enseignant {ens_id} ?"):
            del self.indisp_ens[ens_id]
            self._rafraichir_tree_enseignants()
            self._maj_lbl_stats_pre()

    # ==========================================================================
    # LOGIQUE DE RÉINITIALISATION ET DE RÉSOLUTION
    # ==========================================================================
    def _maj_lbl_stats_pre(self):
        total_h = sum(sum(m["seances"]) for m in self.matieres) * 0.5
        self.lbl_stats.config(
            text=f"Configuration active : {self.effectif} étudiants | {len(self.salles)} salles | {len(self.indisp_ens)} enseignants | {len(self.matieres)} matières ({total_h:g}h au total). Prêt à générer."
        )

    def reinitialiser_donnees(self):
        if messagebox.askyesno("Réinitialiser", "Voulez-vous réinitialiser toutes les données aux valeurs par défaut du M1 CCM ?"):
            eff, s, ind_ens, m = get_default_data()
            self.effectif = eff
            self.var_effectif.set(eff)
            self.salles = copy.deepcopy(s)
            self.indisp_ens = copy.deepcopy(ind_ens)
            self.matieres = copy.deepcopy(m)
            self.planning_actuel = None

            self._rafraichir_tree_matieres()
            self._rafraichir_tree_salles()
            self._rafraichir_tree_enseignants()
            self.dessiner_grille()
            self._maj_lbl_stats_pre()

    def lancer_generation(self):
        self._maj_effectif()
        self.btn_generer.config(state=tk.DISABLED, text="⏳ Résolution SAT en cours...")
        self.lbl_stats.config(text="Encodage CNF et résolution MaxSAT lexicographique (RC2 / PySAT) en cours...")
        self.notebook.select(self.tab_grille)

        # Lancement dans un thread pour ne pas geler l'interface graphique
        threading.Thread(target=self._worker_resolution, daemon=True).start()

    def _worker_resolution(self):
        planning, stats, err_msg = resoudre_edt_dynamique(
            self.effectif,
            self.salles,
            self.indisp_ens,
            self.matieres
        )
        self.after(0, lambda: self._afficher_resultat(planning, stats, err_msg))

    def _afficher_resultat(self, planning, stats, err_msg):
        self.btn_generer.config(state=tk.NORMAL, text="▶ Générer l'emploi du temps")
        if err_msg:
            messagebox.showerror("Échec de résolution", err_msg)
            self.lbl_stats.config(text=f"❌ Échec : {err_msg}")
            return

        self.planning_actuel = planning
        salles_str = " | ".join([f"{r}: {h:.1f}h" for r, h in stats["salles"].items()])
        self.lbl_stats.config(
            text=(
                f"✅ Résolu en {stats['temps']:.2f}s  •  Variables: {stats['vars']}  •  Clauses strictes: {stats['clauses']}\n"
                f"Obj 1 (Heures creuses): {stats['creux']:.1f}h  |  "
                f"Obj 2 (Écart volume): {stats['ecart']:.1f}h  |  "
                f"Obj 3 (Charge salles): {salles_str}"
            )
        )
        self.dessiner_grille()


if __name__ == "__main__":
    app = AppEDT()
    app.mainloop()
