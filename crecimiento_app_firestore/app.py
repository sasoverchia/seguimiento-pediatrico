# app.py
# Seguimiento del Crecimiento - Streamlit + Firestore (MVP)
# Requisitos: streamlit, pandas, numpy, matplotlib, firebase-admin, reportlab, bcrypt

import streamlit as st
import pandas as pd
import numpy as np
import matplotlib.pyplot as plt
from datetime import date, datetime
import json, io, secrets, bcrypt

# Firebase Admin
import firebase_admin
from firebase_admin import credentials, firestore

from reportlab.lib.pagesizes import A4
from reportlab.lib import colors
from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle, Image
from reportlab.lib.styles import getSampleStyleSheet

# Helper WHO loader (demo files in who_tables/)
import os
def load_who_tables():
   WHO_DIR = "who_tables"
   if not os.path.isdir(WHO_DIR):
       return pd.DataFrame()
   frames = []
   for fn in os.listdir(WHO_DIR):
       if fn.endswith(".csv"):
           df = pd.read_csv(os.path.join(WHO_DIR, fn))
           frames.append(df)
   if not frames:
       return pd.DataFrame()
   df = pd.concat(frames, ignore_index=True)
   df.columns = [c.strip().lower() for c in df.columns]
   return df

# Small styling (celestes)
PRIMARY = "#5AA7E0"
BG = "#E9F5FE"
def style():
   st.markdown(f"""
   <style>
       .stApp {{ background: {BG}; }}
       .stButton>button, .st-download-button>button {{ background:{PRIMARY}; color:white; border:none; border-radius:10px; }}
       .block {{ background:white; border-radius:12px; padding:1rem; box-shadow:0 2px 6px rgba(0,0,0,.06); }}
       .pill {{ display:inline-block; background:{PRIMARY}; color:white; padding:.2rem .6rem; border-radius:999px; font-size:.8rem; }}
   </style>
   """, unsafe_allow_html=True)

style()
st.set_page_config(page_title="Seguimiento del Crecimiento", page_icon="👶", layout="centered")

# ---------- Firebase init ----------
def init_firebase():
   """
   Initializes firebase-admin.
   - If running in Streamlit Cloud: enable "Usar credenciales desde Secrets" and set FIREBASE_CREDENTIALS
     to the full JSON (one-line string) in Streamlit Secrets.
   - Or upload the JSON in the app UI (Opciones de conexión).
   - Or place firebase_key.json in the app folder.
   """
   cred_obj = None
   # 1) Secrets (Streamlit Cloud)
   try:
       if st.session_state.get("use_secrets", False) and "FIREBASE_CREDENTIALS" in st.secrets:
           cred_info = json.loads(st.secrets["FIREBASE_CREDENTIALS"])
           cred_obj = credentials.Certificate(cred_info)
   except Exception as e:
       st.error(f"Error leyendo Secrets: {e}")

   # 2) Uploaded JSON stored in session_state
   if cred_obj is None and st.session_state.get("firebase_json"):
       try:
           cred_obj = credentials.Certificate(st.session_state["firebase_json"])
       except Exception as e:
           st.error(f"Error con JSON subido: {e}")

   # 3) Local file firebase_key.json
   if cred_obj is None and os.path.exists("firebase_key.json"):
       try:
           cred_obj = credentials.Certificate("firebase_key.json")
       except Exception:
           cred_obj = None

   if cred_obj is None:
       return None

   if not firebase_admin._apps:
       firebase_admin.initialize_app(cred_obj)
   return firestore.client()

# UI: allow uploading JSON or using Secrets
with st.expander("⚙️ Opciones de conexión (Firebase)"):
   st.session_state["use_secrets"] = st.checkbox("Usar credenciales desde Secrets (Streamlit Cloud)", value=False)
   uploaded = st.file_uploader("O subí aquí tu archivo JSON de Firebase (admin SDK)", type=["json"])
   if uploaded is not None:
       try:
           st.session_state["firebase_json"] = json.load(uploaded)
           st.success("Credenciales cargadas en memoria.")
       except Exception as e:
           st.error(f"No pude leer el JSON: {e}")

db = init_firebase()

# ---------- WHO ----------
who_df = load_who_tables()

# ---------- Auth helpers ----------
def hash_pwd(plain):
   return bcrypt.hashpw(plain.encode(), bcrypt.gensalt()).decode()

def check_pwd(plain, hashed):
   try:
       return bcrypt.checkpw(plain.encode(), hashed.encode())
   except Exception:
       return False

def user_by_email(email):
   if db is None: return None
   q = db.collection("users").where("email", "==", email).limit(1).get()
   return q[0] if q else None

def create_user(role, name, email, pwd):
   if db is None: return None, "DB no inicializada"
   if user_by_email(email): return None, "Ese email ya existe"
   doc = db.collection("users").document()
   doc.set({"role": role, "name": name, "email": email, "pwd_hash": hash_pwd(pwd)})
   return doc, None

def ensure_demo():
   if db is None: return
   if not db.collection("users").limit(1).get():
       doc_ref = db.collection("users").document()
       doc_ref.set({"role":"doctor","name":"Dr. Demo","email":"demo@demo","pwd_hash":hash_pwd("demo")})
       pat_ref = db.collection("patients").document()
       pat_ref.set({
           "doctor_id": doc_ref.id, "name":"Juan Pérez","sex":"M",
           "birth_date": "2023-01-12", "allow_parent_entry": True,
           "link_code":"JP-" + secrets.token_hex(2).upper()
       })
       for row in [
           {"date":"2024-06-12","weight_kg":9.2,"height_cm":74.0,"head_circum_cm":45.0},
           {"date":"2024-12-12","weight_kg":10.4,"height_cm":79.0,"head_circum_cm":46.0},
       ]:
           db.collection("measurements").add({**row, "patient_id": pat_ref.id})

def age_months(birth_date, on_date):
   return (on_date.year - birth_date.year)*12 + (on_date.month - birth_date.month) + (on_date.day - birth_date.day)/30.437

# ---------- App UI: Login / Registro ----------
st.title("Seguimiento del Crecimiento")
if db is None:
   st.warning("Firebase no está configurado aún. Configurá las credenciales en Opciones de conexión.")

ensure_demo()

st.markdown("<div class='block'>", unsafe_allow_html=True)
tab1, tab2 = st.tabs(["Médico", "Padre/Tutor"])

with tab1:
   em = st.text_input("Email", key="doc_email")
   pw = st.text_input("Contraseña", type="password", key="doc_pwd")
   if st.button("Ingresar como Médico", disabled=(db is None)):
       udoc = user_by_email(em)
       if udoc and udoc.to_dict().get("role")=="doctor" and check_pwd(pw, udoc.to_dict()["pwd_hash"]):
           st.session_state["user_id"] = udoc.id
           st.session_state["role"] = "doctor"
           st.experimental_rerun()
       else:
           st.error("Credenciales inválidas")
   st.markdown("---")
   st.subheader("Crear cuenta de Médico")
   name = st.text_input("Nombre", key="doc_name_reg")
   em2 = st.text_input("Email ", key="doc_email_reg")
   pw2 = st.text_input("Contraseña ", type="password", key="doc_pwd_reg")
   if st.button("Registrarme como Médico", disabled=(db is None)):
       _, err = create_user("doctor", name or "Médico", em2, pw2 or "1234")
       st.success("Cuenta creada. Ingresá arriba.") if not err else st.error(err)

with tab2:
   em = st.text_input("Email", key="par_email")
   pw = st.text_input("Contraseña", type="password", key="par_pwd")
   if st.button("Ingresar como Padre/Tutor", disabled=(db is None)):
       udoc = user_by_email(em)
       if udoc and udoc.to_dict().get("role")=="parent" and check_pwd(pw, udoc.to_dict()["pwd_hash"]):
           st.session_state["user_id"] = udoc.id
           st.session_state["role"] = "parent"
           st.experimental_rerun()
       else:
           st.error("Credenciales inválidas")
   st.markdown("---")
   st.subheader("Crear cuenta de Padre/Tutor")
   name = st.text_input("Nombre", key="par_name_reg")
   em2 = st.text_input("Email ", key="par_email_reg")
   pw2 = st.text_input("Contraseña ", type="password", key="par_pwd_reg")
   if st.button("Registrarme como Padre/Tutor", disabled=(db is None)):
       _, err = create_user("parent", name or "Padre/Tutor", em2, pw2 or "1234")
       st.success("Cuenta creada. Ingresá arriba.") if not err else st.error(err)

st.markdown("</div>", unsafe_allow_html=True)

# ---------- Router ----------
uid = st.session_state.get("user_id")
role = st.session_state.get("role")

def fig_to_png(fig):
   buf = io.BytesIO()
   fig.savefig(buf, format="png", dpi=200, bbox_inches="tight")
   buf.seek(0)
   return buf.getvalue()

def build_pdf(pdoc, meas_df, fig):
   buf = io.BytesIO()
   doc = SimpleDocTemplate(buf, pagesize=A4, title="Informe de Crecimiento")
   styles = getSampleStyleSheet()
   story = []
   story.append(Paragraph("<b>Informe de Crecimiento</b>", styles["Title"]))
   info = f"Paciente: {pdoc.get('name','')}  |  Sexo: {pdoc.get('sex','')}  |  Nac.: {pdoc.get('birth_date','')}"
   story.append(Paragraph(info, styles["Normal"])); story.append(Spacer(1,12))
   img_bytes = fig_to_png(fig)
   story.append(Image(io.BytesIO(img_bytes), width=500, height=300)); story.append(Spacer(1,12))
   table_data = [["Fecha","Edad (m)","Peso (kg)","Talla (cm)","PC (cm)"]]
   for _, r in meas_df.sort_values("date").iterrows():
       table_data.append([r["date"].isoformat(), f"{r['age_months']:.1f}", r.get("weight_kg",""), r.get("height_cm",""), r.get("head_circum_cm","")])
   t = Table(table_data, hAlign="LEFT")
   t.setStyle(TableStyle([("BACKGROUND",(0,0),(-1,0), colors.HexColor("#e6f2fb")),
                          ("GRID",(0,0),(-1,-1),0.5,colors.grey),
                          ("FONTNAME",(0,0),(-1,0),"Helvetica-Bold")]))
   story.append(t)
   doc.build(story)
   buf.seek(0)
   return buf.getvalue()

def nearest_table(measure, sex):
   if who_df.empty: return pd.DataFrame()
   df = who_df.copy()
   df = df[df["measure"]==measure]
   df = df[df["sex"].str.upper()==sex.upper()]
   return df.sort_values("age_months")

def plot_patient(db, pid, pdoc, read_only=False):
   st.markdown("### Curvas de crecimiento")
   ms = db.collection("measurements").where("patient_id","==",pid).get()
   if not ms:
       st.info("Aún no hay mediciones."); return
   meas = pd.DataFrame([m.to_dict() for m in ms])
   meas["date"] = pd.to_datetime(meas["date"]).dt.date
   birth = datetime.fromisoformat(pdoc["birth_date"]).date()
   meas["age_months"] = meas["date"].apply(lambda d: age_months(birth, d))
   chart = st.selectbox(
       "Tipo de curva",
       options=["weight_for_age","height_for_age","bmi_for_age","hc_for_age"],
       format_func=lambda x: {"weight_for_age":"Peso / Edad","height_for_age":"Talla / Edad","bmi_for_age":"IMC / Edad","hc_for_age":"Perímetro cefálico / Edad"}[x],
   )
   if chart=="bmi_for_age":
       meas["bmi"] = (meas["weight_kg"] / ((meas["height_cm"]/100.0)**2)).replace([np.inf,-np.inf], np.nan)
       y, ylab = "bmi", "IMC (kg/m²)"
   elif chart=="height_for_age":
       y, ylab = "height_cm", "Talla (cm)"
   elif chart=="hc_for_age":
       y, ylab = "head_circum_cm", "PC (cm)"
   else:
       y, ylab = "weight_kg", "Peso (kg)"
   fig = plt.figure(figsize=(6,4)); ax = fig.gca()
   table = nearest_table(chart, pdoc["sex"])
   if not table.empty:
       xs = table["age_months"].values
       for col, label in [("p3","P3"),("p15","P15"),("p50","P50"),("p85","P85"),("p97","P97")]:
           if col in table.columns:
               ax.plot(xs, table[col].values, linewidth=1, label=label)
   ax.scatter(meas["age_months"], meas[y], s=40)
   ax.plot(meas["age_months"], meas[y], linewidth=1, alpha=.5)
   ax.set_xlabel("Edad (meses)"); ax.set_ylabel(ylab); ax.grid(True, alpha=.2); ax.legend(loc="best", fontsize=8)
   st.pyplot(fig)
   csv = meas[["date","age_months","weight_kg","height_cm","head_circum_cm"]].to_csv(index=False).encode()
   st.download_button("Descargar mediciones (CSV)", data=csv, file_name=f"{pdoc['name']}_mediciones.csv")
   st.download_button("Descargar gráfico (PNG)", data=fig_to_png(fig), file_name=f"{pdoc['name']}_curva.png")
   if st.button("Exportar informe PDF"):
       pdf_bytes = build_pdf(pdoc, meas, fig)
       st.download_button("Descargar PDF", data=pdf_bytes, file_name=f"{pdoc['name']}_informe.pdf", mime="application/pdf")

# Logged-in views
if uid and db is not None:
   cols = st.columns([1,1,1])
   with cols[0]:
       udoc = db.collection("users").document(uid).get()
       st.markdown(f"**Sesión:** <span class='pill'>{udoc.to_dict().get('name','')} — {role}</span>", unsafe_allow_html=True)
   with cols[2]:
       if st.button("Cerrar sesión"):
           st.session_state.clear()
           st.experimental_rerun()

   if role == "doctor":
       st.markdown("<div class='block'>", unsafe_allow_html=True)
       st.markdown("### Pacientes")
       pats = db.collection("patients").where("doctor_id","==",uid).get()
       pats_list = [(p.id, p.to_dict()) for p in pats]
       options = ["(Nuevo)"] + [f"{p[1]['name']} ({p[1]['sex']})" for p in pats_list]
       sel = st.selectbox("Seleccionar paciente", options=options)
       if sel == "(Nuevo)":
           with st.form("new_patient"):
               name = st.text_input("Nombre y apellido")
               sex = st.selectbox("Sexo", ["M","F"])
               bd = st.date_input("Fecha de nacimiento", value=date(2023,1,1), min_value=date(2000,1,1), max_value=date.today())
               allow = st.checkbox("Permitir que la familia cargue mediciones", value=True)
               if st.form_submit_button("Crear paciente"):
                   link = f"{(name or 'XX')[:2].upper()}-"+secrets.token_hex(2).upper()
                   ref = db.collection("patients").document()
                   ref.set({"doctor_id":uid,"name":name,"sex":sex,"birth_date":bd.isoformat(),"allow_parent_entry":allow,"link_code":link})
                   st.success(f"Paciente creado. Código de vinculación: **{link}**")
       else:
           idx = options.index(sel)-1
           pid, pdoc = pats_list[idx]
           st.markdown(f"**Código de vinculación:** `{pdoc.get('link_code','')}` · {'Familia puede cargar' if pdoc.get('allow_parent_entry') else 'Solo médico'}")
           with st.form("add_meas"):
               st.markdown("#### Agregar medición")
               d = st.date_input("Fecha", value=date.today())
               w = st.number_input("Peso (kg)", min_value=0.0, step=0.1, format="%.2f")
               h = st.number_input("Talla (cm)", min_value=0.0, step=0.1, format="%.1f")
               hc = st.number_input("Perímetro cefálico (cm)", min_value=0.0, step=0.1, format="%.1f")
               if st.form_submit_button("Guardar medición"):
                   db.collection("measurements").add({
                       "patient_id": pid, "date": d.isoformat(),
                       "weight_kg": float(w) if w else None, "height_cm": float(h) if h else None, "head_circum_cm": float(hc) if hc else None
                   })
                   st.success("Medición guardada")
           plot_patient(db, pid, pdoc)
       st.markdown("</div>", unsafe_allow_html=True)

   else:
       st.markdown("<div class='block'>", unsafe_allow_html=True)
       st.markdown("### Vincular hijo/a")
       code = st.text_input("Código de vinculación provisto por el médico")
       if st.button("Vincular"):
           pat_q = db.collection("patients").where("link_code","==",code).limit(1).get()
           if pat_q:
               pat = pat_q[0]
               db.collection("parent_links").add({"parent_id":uid,"patient_id":pat.id})
               st.success(f"Vinculado a {pat.to_dict().get('name','')}")
           else:
               st.error("Código no encontrado")
       links = db.collection("parent_links").where("parent_id","==",uid).get()
       plist = [db.collection("patients").document(l.to_dict()["patient_id"]).get() for l in links]
       if plist:
           names = [p.to_dict().get("name","") for p in plist]
           sel_idx = st.selectbox("Hijos vinculados", range(len(names)), format_func=lambda ix: names[ix])
           pdoc = plist[sel_idx].to_dict(); pid = plist[sel_idx].id
           if pdoc.get("allow_parent_entry", False):
               with st.form("add_meas_parent"):
                   st.markdown("#### Agregar medición (habilitado por el médico)")
                   d = st.date_input("Fecha", value=date.today())
                   w = st.number_input("Peso (kg)", min_value=0.0, step=0.1, format="%.2f")
                   h = st.number_input("Talla (cm)", min_value=0.0, step=0.1, format="%.1f")
                   hc = st.number_input("Perímetro cefálico (cm)", min_value=0.0, step=0.1, format="%.1f")
                   if st.form_submit_button("Guardar medición"):
                       db.collection("measurements").add({
                           "patient_id": pid, "date": d.isoformat(),
                           "weight_kg": float(w) if w else None, "height_cm": float(h) if h else None, "head_circum_cm": float(hc) if hc else None
                       })
                       st.success("Medición guardada")
           plot_patient(db, pid, pdoc, read_only=True)
       st.markdown("</div>", unsafe_allow_html=True)

else:
   if db is None:
       st.info("Configura las credenciales de Firebase en Opciones de conexión para poder usar la app.")
