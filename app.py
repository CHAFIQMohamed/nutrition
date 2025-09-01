import json
from pathlib import Path
import math

import pandas as pd
import streamlit as st

# -------------------------
# Configuration / constants
# -------------------------
DATA_PATH = Path("data/ciqual_compact.json")

PRESET_PORTIONS = [50, 100, 150]  # grams
ROUND_RULES = {
    "kcal": 0,   # 0 decimals for kcal
    "g": 1,      # 1 decimal for grams
    "mg": 0,     # example if you add mg nutrients later
    "µg": 0,     # example if you add µg nutrients later
}

SOURCE_NOTE = (
    "Source: CIQUAL (ANSES), Licence Ouverte Etalab. "
    "Valeurs pour portion choisie calculées à partir des données pour 100 g."
)

# --------------
# App utilities
# --------------
@st.cache_data
def load_ciqual(path: Path) -> pd.DataFrame:
    with open(path, "r", encoding="utf-8") as f:
        records = json.load(f)
    df = pd.DataFrame(records)

    # Expand nutrients dict into columns
    nutrients = df["nutrients_per_100g"].apply(pd.Series)
    df = pd.concat([df.drop(columns=["nutrients_per_100g"]), nutrients], axis=1)

    # Ensure expected columns exist
    for col in ["energy_kcal_ue1169", "water_g","protein_g"]:
        if col not in df.columns:
            df[col] = pd.NA

    # Safe display name
    def safe_str(x):
        return x if isinstance(x, str) else ""

    df["display_name"] = df["name_fr"].apply(safe_str)

    # Build a safe category path: handle missing dicts / NaNs
    def safe_cat_path(cat):
        if not isinstance(cat, dict):
            return ""
        parts = [
            safe_str(cat.get("group_fr")),
            safe_str(cat.get("subgroup_fr")),
            safe_str(cat.get("subsubgroup_fr")),
        ]
        parts = [p for p in parts if p]  # drop empties
        return " > ".join(parts)

    # If 'category' is missing, create empty dicts
    if "category" not in df.columns:
        df["category"] = [{} for _ in range(len(df))]

    df["category_path"] = df["category"].apply(safe_cat_path)

    return df


def kcal_for_portion(kcal_per_100g, grams):
    if pd.isna(kcal_per_100g) or kcal_per_100g is None:
        return None
    return float(kcal_per_100g) * grams / 100.0


def water_for_portion(water_per_100g, grams):
    if pd.isna(water_per_100g) or water_per_100g is None:
        return None
    return float(water_per_100g) * grams / 100.0

def protein_for_portion(protein_g, grams):
    if pd.isna(protein_g) or protein_g is None:
        return None
    return float(protein_g) * grams / 100.0

def fmt(value, unit="kcal"):
    if value is None or (isinstance(value, float) and math.isnan(value)):
        return "—"
    decimals = ROUND_RULES.get(unit, 1)
    return f"{round(float(value), decimals):.{decimals}f}"


def ensure_session():
    if "dish_items" not in st.session_state:
        # list of dicts: {alim_code, name, grams, kcal, water_g}
        st.session_state.dish_items = []


def add_to_dish(row: pd.Series, grams: float):
    kcal = kcal_for_portion(row["energy_kcal_ue1169"], grams)
    water = water_for_portion(row["water_g"], grams)
    protein = protein_for_portion(row["protein_g"], grams)
    st.session_state.dish_items.append({
        "alim_code": int(row["alim_code"]),
        "name": row["display_name"],
        "grams": grams,
        "kcal": kcal,
        "water_g": water,
        "protein_g": protein
    })


def dish_totals():
    grams = sum(item["grams"] for item in st.session_state.dish_items)
    kcal = sum((item["kcal"] or 0) for item in st.session_state.dish_items)
    water = sum((item["water_g"] or 0) for item in st.session_state.dish_items)
    protein = sum((item["protein_g"] or 0) for item in st.session_state.dish_items)
    return grams, kcal, water, protein


def mifflin_st_jeor(sex: str, weight_kg: float, height_cm: float, age_yrs: int) -> float:
    """
    Basal Metabolic Rate (BMR) using Mifflin-St Jeor
    M (male): 10W + 6.25H - 5A + 5
    F (female): 10W + 6.25H - 5A - 161
    """
    if sex.lower().startswith("h"):   # homme
        return 10*weight_kg + 6.25*height_cm - 5*age_yrs + 5
    else:                             # femme (default)
        return 10*weight_kg + 6.25*height_cm - 5*age_yrs - 161


# ----------
# UI Layout
# ----------
st.set_page_config(page_title="Nutrition (CIQUAL) – MVP", page_icon="🍎", layout="centered")
ensure_session()
df = load_ciqual(DATA_PATH)

st.title("🍎 Nutrition MVP – CIQUAL")

tabs = st.tabs(["🔎 Recherche aliment", "🍽️ Composez un plat", "🧮 Besoin énergétique"])

# ---------------------------
# Tab 1: Food lookup
# ---------------------------
# ...existing code...

with tabs[0]:
    st.subheader("Recherche aliment")
    col1, col2 = st.columns([2, 1])
    with col1:
        # --- NEW: Category selection first ---
        categories = df["category_path"].dropna().unique()
        categories = sorted([c for c in categories if c])  # Remove empty
        selected_cat = st.selectbox("Choisir une catégorie", options=["Toutes"] + categories)
        # Aliment search within category
        search = st.text_input("Rechercher un aliment (nom)", "")
    with col2:
        portion = st.selectbox("Portion (g)", options=PRESET_PORTIONS + ["Personnalisée"], index=1)
        custom_g = None
        if portion == "Personnalisée":
            custom_g = st.number_input("Grammage personnalisé (g)", min_value=1, max_value=2000, value=120)
            grams = float(custom_g)
        else:
            grams = float(portion)

    # --- NEW: Filter by category first ---
    if selected_cat != "Toutes":
        cat_mask = df["category_path"] == selected_cat
        df_cat = df[cat_mask].copy()
    else:
        df_cat = df.copy()

    # Filter by search term within selected category
    if search.strip():
        mask = df_cat["display_name"].str.contains(search, case=False, na=False)
        view = df_cat[mask].copy()
    else:
        view = df_cat.copy()

    # Selector
    options = view.sort_values("display_name")
    if options.empty:
        st.info("Aucun aliment trouvé. Essayez un autre terme ou une autre catégorie.")
    else:
        pick = st.selectbox(
            "Choisir un aliment",
            options=options.index,
            format_func=lambda i: f'{options.loc[i, "display_name"]}  ({options.loc[i, "category_path"]})' if options.loc[i, "category_path"] else options.loc[i, "display_name"],
        )
        row = options.loc[pick]

        # Calculs
        kcal = kcal_for_portion(row["energy_kcal_ue1169"], grams)
        water = water_for_portion(row["water_g"], grams)
        protein = protein_for_portion(row["protein_g"], grams)
        st.markdown("#### Valeurs pour la portion choisie")
        c1, c2, c3, c4 = st.columns(4)
        c1.metric("Énergie (kcal)", fmt(kcal, "kcal"))
        c2.metric("Eau (g)", fmt(water, "g"))
        c3.metric("Portion (g)", fmt(grams, "g"))
        c4.metric("Protéines (g)", fmt(protein, "g"))

        st.caption(SOURCE_NOTE)

        # Add to dish
        st.markdown("---")
        st.markdown("**Ajouter au plat**")
        add_g = st.number_input("Grammage à ajouter (g)", min_value=1, max_value=2000, value=int(grams), key="add_g_lookup")
        if st.button("➕ Ajouter cet aliment au plat"):
            add_to_dish(row, float(add_g))
            st.success(f"Ajouté: {row['display_name']} ({add_g} g)")

# ---------------------------
# Tab 2: Dish builder
# ---------------------------
with tabs[1]:
    st.subheader("Composez un plat / assiette")
    if not st.session_state.dish_items:
        st.info("Votre plat est vide. Ajoutez des aliments depuis l’onglet **Recherche aliment**.")
    else:
        # Show table
        df_dish = pd.DataFrame(st.session_state.dish_items)
        df_dish_view = df_dish.rename(columns={
            "name": "Aliment",
            "grams": "Grammage (g)",
            "kcal": "Énergie (kcal)",
            "water_g": "Eau (g)",
            "protein_g": "Protéines (g)"
        })[["Aliment", "Grammage (g)", "Énergie (kcal)", "Eau (g)", "Protéines (g)"]].copy()

        # Apply rounding for display
     # Apply formatting for display (keep as strings — avoids float('—') crash)
        if "Grammage (g)" in df_dish_view:
            df_dish_view["Grammage (g)"] = df_dish_view["Grammage (g)"].apply(lambda x: fmt(x, "g"))
        if "Énergie (kcal)" in df_dish_view:
            df_dish_view["Énergie (kcal)"] = df_dish_view["Énergie (kcal)"].apply(lambda x: fmt(x, "kcal"))
        if "Eau (g)" in df_dish_view:
            df_dish_view["Eau (g)"] = df_dish_view["Eau (g)"].apply(lambda x: fmt(x, "g"))
        if "Protéines (g)" in df_dish_view:
            df_dish_view["Protéines (g)"] = df_dish_view["Protéines (g)"].apply(lambda x: fmt(x, "g"))

        st.dataframe(df_dish_view, use_container_width=True)

        # Totals
        grams_t, kcal_t, water_t, protein_t = dish_totals()
        st.markdown("#### Totaux du plat")
        t1, t2, t3, t4 = st.columns(4)
        t1.metric("Poids total (g)", fmt(grams_t, "g"))
        t2.metric("Énergie totale (kcal)", fmt(kcal_t, "kcal"))
        t3.metric("Eau totale (g)", fmt(water_t, "g"))
        t4.metric("Protéines totales (g)", fmt(protein_t, "g"))
        st.caption(SOURCE_NOTE)

        # Remove items
        st.markdown("---")
        st.markdown("**Gérer les éléments**")
        if st.button("🗑️ Vider le plat"):
            st.session_state.dish_items = []
            st.success("Plat vidé.")
        else:
            names_for_remove = [f"{i+1}. {it['name']} ({int(it['grams'])} g)" for i, it in enumerate(st.session_state.dish_items)]
            idx_to_remove = st.selectbox("Supprimer un élément", options=list(range(len(names_for_remove))), format_func=lambda i: names_for_remove[i])
            if st.button("Retirer la sélection"):
                removed = st.session_state.dish_items.pop(idx_to_remove)
                st.success(f"Retiré: {removed['name']} ({int(removed['grams'])} g)")

# ---------------------------
# Tab 3: Needs calculator
# ---------------------------
with tabs[2]:
    st.subheader("Calcul des besoins journaliers (kcal)")
    st.caption("Formule Mifflin-St Jeor + facteur d’activité. Ce n’est pas un avis médical.")

    c1, c2 = st.columns(2)
    with c1:
        sex = st.selectbox("Sexe", ["Homme", "Femme"])
        age = st.number_input("Âge (années)", min_value=10, max_value=120, value=30, step=1)
        height_cm = st.number_input("Taille (cm)", min_value=100, max_value=250, value=175, step=1)
        weight_kg = st.number_input("Poids (kg)", min_value=30.0, max_value=300.0, value=70.0, step=0.1)
    with c2:
        activity_label = st.selectbox(
            "Niveau d’activité",
            [
                "Sédentaire (peu ou pas d’exercice)",
                "Léger (1-3 séances/semaine)",
                "Modéré (3-5 séances/semaine)",
                "Élevé (6-7 séances/semaine)",
                "Athlète / très élevé"
            ],
            index=1
        )
        prefs = st.text_area("Préférences / remarques (optionnel)", placeholder="Ex: végétarien, halal, sans lactose…")

    # Activity factors
    af_map = {
        "Sédentaire (peu ou pas d’exercice)": 1.2,
        "Léger (1-3 séances/semaine)": 1.375,
        "Modéré (3-5 séances/semaine)": 1.55,
        "Élevé (6-7 séances/semaine)": 1.725,
        "Athlète / très élevé": 1.9
    }
    AF = af_map[activity_label]

    bmr = mifflin_st_jeor(sex, weight_kg, height_cm, age)
    tdee = bmr * AF

    # Simple guidance buckets (optional)
    loss_10 = tdee - 500
    gain_10 = tdee + 300

    s1, s2, s3 = st.columns(3)
    s1.metric("BMR (kcal/jour)", fmt(bmr, "kcal"))
    s2.metric("TDEE (entretien)", fmt(tdee, "kcal"))
    s3.metric("Objectif (perte ~−500 / gain +300)", f"{fmt(loss_10, 'kcal')} / {fmt(gain_10, 'kcal')}")

    with st.expander("Détails et limites"):
        st.write(
            "• BMR via Mifflin-St Jeor. TDEE = BMR × facteur d’activité.\n"
            "• Ces estimations ne remplacent pas un avis médical.\n"
            "• Ajustez selon le contexte clinique et les préférences du patient."
        )
