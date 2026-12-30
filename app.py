import streamlit as st
import pandas as pd
from datetime import datetime, timedelta, timezone

# Hora local (Ciudad de México, UTC-6 fijo, sin horario de verano desde 2022).
# La app corre en un servidor con hora UTC; sin esto, las horas salían 6 horas adelante.
ZONA_MEXICO = timezone(timedelta(hours=-6))

def ahora_local():
    return datetime.now(ZONA_MEXICO)
import threading
import requests
import json
import base64
import urllib.parse

# --- Pruebas mensuales: catálogo precargado y generador por plantilla FO-ACP-090 Rev. 1 ---
try:
    from catalogo_pruebas import PRUEBAS_MENSUALES, ASIGNACIONES_PRUEBAS
    from generar_formato import generar_formato as _generar_formato_plantilla
    import os as _os_pm
    _PLANTILLA_PM = _os_pm.path.join(_os_pm.path.dirname(_os_pm.path.abspath(__file__)), "plantilla_fo_acp_090.xlsx")
    def _instalar_fuentes_pm():
        try:
            import shutil as _sh, subprocess as _sp
            _base = _os_pm.path.dirname(_os_pm.path.abspath(__file__))
            _dest = _os_pm.path.expanduser("~/.local/share/fonts")
            _os_pm.makedirs(_dest, exist_ok=True)
            for _f in ("Lora-Regular.ttf", "Roboto-Regular.ttf", "Roboto-Bold.ttf"):
                _src = _os_pm.path.join(_base, "fonts", _f)
                if _os_pm.path.exists(_src):
                    _sh.copyfile(_src, _os_pm.path.join(_dest, _f))
                else:
                    try:
                        import base64 as _b64m
                        from fuentes_embebidas import FUENTES_B64 as _FB
                        with open(_os_pm.path.join(_dest, _f), "wb") as _fh:
                            _fh.write(_b64m.b64decode("".join(_FB[_f])))
                    except Exception:
                        pass
            _sp.run(["fc-cache", "-f"], capture_output=True, timeout=60)
        except Exception:
            pass
    def generar_pdf_prueba(datos):
        import tempfile as _tf
        _instalar_fuentes_pm()
        datos_formato = {
            "fecha": datos.get("fecha", ""),
            "responsable": datos.get("responsable", ""),
            "planta": datos.get("planta", ""),
            "periodicidad": datos.get("periodicidad", ""),
            "prueba": datos.get("prueba", ""),
            "codigo": datos.get("codigo", ""),
            "clave": datos.get("clave", ""),
            "cantidad": datos.get("cantidad", ""),
            "caracteristica": datos.get("caracteristica", ""),
            "especificacion": datos.get("especificacion", ""),
            "valores": list(datos.get("valores") or []),
            "resultado": datos.get("resultado", ""),
            "conforme": bool(datos.get("conforme", True)),
            "observaciones": datos.get("observaciones", ""),
        }
        salida = _tf.mkdtemp(prefix="pm_salida_")
        # Recargar el generador para no usar una versión en caché del servidor
        import importlib as _il_pm, generar_formato as _gf_pm
        _il_pm.reload(_gf_pm)
        _xlsx, ruta_pdf, _n = _gf_pm.generar_formato(
            datos_formato, _PLANTILLA_PM, list(datos.get("fotos") or []), carpeta_salida=salida)
        with open(ruta_pdf, "rb") as f:
            return f.read()
except Exception:
    PRUEBAS_MENSUALES = []
    ASIGNACIONES_PRUEBAS = []
    generar_pdf_prueba = None

# --- Soporte HEIC/HEIF: registrar el opener una sola vez al arrancar ---
try:
    from pillow_heif import register_heif_opener as _register_heif_opener
    _register_heif_opener()
except Exception:
    pass

# --- Configuración Base de Datos Invisible ---
WEBHOOK_URL = "https://script.google.com/macros/s/AKfycbzKz2I-_NrWneexvxl6D78NELPu0An1YpDXsYgwsRf28L1LgLoycRFe8vB0d2RY6bTrug/exec"

def enviar_app_google_sheets(datos):
    # Devuelve True solo si el servidor responde OK; reintenta una vez.
    # Antes el fallo era silencioso y la app decía "enviado" sin registrar.
    if WEBHOOK_URL == "TU_LINK_AQUI":
        return False
    for intento in range(2):
        try:
            resp = requests.post(WEBHOOK_URL, json=datos, timeout=30)
            if resp.status_code == 200:
                return True
        except Exception:
            pass
        if intento == 0:
            import time as _time
            _time.sleep(2)
    return False

# --- Fotos de la entrega de turno: se comprimen y se mandan al segundo webhook ---
# El segundo webhook (Apps Script "Fotos entrega de turno") guarda las fotos en
# Drive y registra la entrega completa; un proceso aparte las pasa a la base Excel.
# Pega aquí la URL de la aplicación web del script cuando esté creado.
FOTOS_WEBHOOK_URL = "https://script.google.com/macros/s/AKfycbz7Y0-vqtQzHoEtdI1DPFx53JbYr5I6BSHHK9WfewbVl9YOONTDcicbFdQHCFQ1ExS-Sw/exec"

def foto_a_base64(archivo):
    """Comprime una foto a 1024 px JPEG calidad 70 y la devuelve en base64. Un PDF se envía tal cual. HEIC/HEIF se convierte a JPEG (requiere pillow-heif)."""
    if archivo is None:
        return None
    try:
        datos = archivo.getvalue()
    except Exception:
        return None
    nombre = getattr(archivo, "name", "foto.jpg")
    if nombre.lower().endswith(".pdf"):
        return {"nombre": nombre, "tipo": "application/pdf", "datos": base64.b64encode(datos).decode("utf-8")}
    try:
        import io
        from PIL import Image
        try:
            from pillow_heif import register_heif_opener
            register_heif_opener()
        except Exception:
            pass
        img = Image.open(io.BytesIO(datos))
        try:
            # Decodifica a baja resolución (fotos de celular muy grandes)
            img.draft("RGB", (1024, 1024))
        except Exception:
            pass
        img = img.convert("RGB")
        img.thumbnail((1024, 1024), Image.LANCZOS)
        buf = io.BytesIO()
        img.save(buf, "JPEG", quality=70, optimize=True)
        return {"nombre": nombre.rsplit(".", 1)[0] + ".jpg", "tipo": "image/jpeg", "datos": base64.b64encode(buf.getvalue()).decode("utf-8")}
    except Exception:
        if nombre.lower().endswith((".heic", ".heif")):
            return None
        # Solo devolver los bytes crudos si de verdad son una imagen legible;
        # si no, reportar fallo (None) para que la interfaz avise al usuario.
        try:
            Image.open(io.BytesIO(datos)).verify()
        except Exception:
            return None
        return {"nombre": nombre, "tipo": "image/jpeg", "datos": base64.b64encode(datos).decode("utf-8")}

def fotos_de(archivos, punto):
    """Convierte uno o varios archivos subidos a la lista de fotos de un punto."""
    out, _fallidas = fotos_de_detalle(archivos, punto)
    return out

def fotos_de_detalle(archivos, punto):
    """Como fotos_de, pero además devuelve los nombres de archivos que no se pudieron procesar."""
    if not archivos:
        return [], []
    if not isinstance(archivos, list):
        archivos = [archivos]
    out = []
    fallidas = []
    for a in archivos:
        f = foto_a_base64(a)
        if f:
            f["punto"] = punto
            out.append(f)
        else:
            fallidas.append(getattr(a, "name", "foto sin nombre"))
    return out, fallidas

def enviar_fotos_entrega(datos):
    # Un solo POST por entrega (el webhook registra la entrega completa).
    # Verifica la respuesta del servidor: si no confirma, reintenta una vez
    # y deja registro del fallo en fotos_fallidas.log (antes el fallo era
    # silencioso y la entrega con sus fotos se perdía sin avisar).
    # El servidor es idempotente por fecha|hora|nombre: un reintento tras
    # una respuesta perdida responde duplicado:true y cuenta como éxito.
    if not FOTOS_WEBHOOK_URL or FOTOS_WEBHOOK_URL == "TU_URL_DEL_SCRIPT_DE_FOTOS":
        return {"ok": False, "error": "sin_url"}
    n_fotos = len(datos.get("fotos") or [])
    ultimo_error = None
    for intento in range(2):
        try:
            resp = requests.post(FOTOS_WEBHOOK_URL, json=datos, timeout=120)
            try:
                cuerpo = resp.json()
            except Exception:
                cuerpo = {}
            if resp.status_code == 200 and cuerpo.get("ok"):
                if cuerpo.get("duplicado"):
                    return {"ok": True, "duplicado": True, "fotos_guardadas": n_fotos}
                guardadas = cuerpo.get("fotos_guardadas", n_fotos)
                if guardadas == n_fotos:
                    if cuerpo.get("errores"):
                        print(f"enviar_fotos_entrega: fotos con error: {cuerpo.get('errores')}")
                    return {"ok": True, "fotos_guardadas": guardadas}
                ultimo_error = f"fotos_guardadas={guardadas} de {n_fotos}"
            else:
                ultimo_error = f"HTTP {resp.status_code}: {str(cuerpo)[:200]}"
        except Exception as e:
            ultimo_error = str(e)
        if intento == 0:
            import time as _time
            _time.sleep(2)
    try:
        import os as _os
        _ruta = _os.path.join(_os.path.dirname(_os.path.abspath(__file__)), "fotos_fallidas.log")
        with open(_ruta, "a", encoding="utf-8") as _fh:
            _fh.write(
                f"{ahora_local().isoformat()} entrega {datos.get('fecha')} "
                f"{datos.get('hora')} {datos.get('nombre')} fotos={n_fotos} "
                f"error={ultimo_error}\n"
            )
    except Exception:
        pass
    print(f"enviar_fotos_entrega: falló tras reintento: {ultimo_error}")
    return {"ok": False, "error": ultimo_error}

# --- Registro de Rafia en la base: cada medición se guarda en la hoja "Rafia" ---
# El webhook (Apps Script "Rafia base de datos") registra la medición en la hoja
# "Rafia" de la base de datos app calidad, sin tocar la hoja de tubos (Hoja 1).
# Pega aquí la URL de la aplicación web del script cuando esté creado.
RAFIA_WEBHOOK_URL = "https://script.google.com/macros/s/AKfycby4cUXL0QbfR7OBeDJRkK5mrtd05gvX_gFELRMADU7gVs1vtcSV8RgfikzuYJaqQgdx/exec"

def enviar_rafia(datos):
    try:
        if RAFIA_WEBHOOK_URL and RAFIA_WEBHOOK_URL != "TU_URL_DEL_SCRIPT_DE_RAFIA":
            requests.post(RAFIA_WEBHOOK_URL, json=datos, timeout=10)
    except Exception:
        pass

# Configuración de la página
st.set_page_config(
    page_title='Cálculos de tubos de perfileria', 
    page_icon='https://raw.githubusercontent.com/juandiegoruedajoc-dev/control-calidad-truper/main/logotipo%20de%20truper.png', 
    layout='wide', 
    initial_sidebar_state='collapsed'
)

manifest_json = """
{
  "name": "Cálculos de tubos de perfileria",
  "short_name": "Cálculos Truper",
  "theme_color": "#ffffff",
  "background_color": "#ffffff",
  "display": "standalone",
  "icons": [
    {
      "src": "https://raw.githubusercontent.com/juandiegoruedajoc-dev/control-calidad-truper/main/logotipo%20de%20truper.png",
      "sizes": "192x192",
      "type": "image/png"
    },
    {
      "src": "https://raw.githubusercontent.com/juandiegoruedajoc-dev/control-calidad-truper/main/logotipo%20de%20truper.png",
      "sizes": "512x512",
      "type": "image/png"
    }
  ]
}
"""
manifest_b64 = base64.b64encode(manifest_json.encode('utf-8')).decode('utf-8')

st.markdown(
    f'<link rel="manifest" href="data:application/manifest+json;base64,{manifest_b64}">'
    '<link rel="apple-touch-icon" href="https://raw.githubusercontent.com/juandiegoruedajoc-dev/control-calidad-truper/main/logotipo%20de%20truper.png">'
    '<meta name="apple-mobile-web-app-title" content="Cálculos Truper">'
    '<meta name="application-name" content="Cálculos Truper">',
    unsafe_allow_html=True
)

st.markdown("""
    <style>
    body, html, .stApp {
        overscroll-behavior-y: auto !important;
    }
    .big-title {
        font-size: 3rem !important;
        font-weight: 800 !important;
        text-align: center;
        margin-bottom: 0px !important;
    }
    .rafia-card {
        background-color: #f9f9f9;
        border: 2px solid #F0711B;
        border-radius: 10px;
        padding: 30px;
        text-align: center;
        margin-top: 15px;
        box-shadow: 0 4px 8px rgba(0,0,0,0.1);
    }
    .rafia-title {
        font-size: 1.6rem;
        color: #555;
        margin-bottom: 15px;
    }
    .rafia-value {
        font-size: 3rem;
        font-weight: 900;
        color: #F0711B;
    }
    </style>
""", unsafe_allow_html=True)

col_img1, col_img2, col_img3 = st.columns([1, 2, 1])
with col_img2:
    st.image("https://raw.githubusercontent.com/juandiegoruedajoc-dev/control-calidad-truper/main/logotipo%20de%20truper.png", width=180)

# --- Lógica de Equipos (Google Sheets) ---
@st.cache_data(ttl=60)
def cargar_equipos():
    url = "https://docs.google.com/spreadsheets/d/12wzscTu7K44OGYXzy1sjW77fPd2x7RmI/export?format=csv&gid=23729576"
    try:
        df = pd.read_csv(url, skiprows=13, header=None, encoding='utf-8')
        equipos = []
        for index, row in df.iterrows():
            codigo = str(row[1]).strip()
            if pd.isna(codigo) or codigo == 'nan' or not codigo:
                continue
                
            descripcion = str(row[2]).strip()
            fecha_str = str(row[7]).strip()
            ubicacion = str(row[10]).strip()
            status = str(row[13]).strip()
            
            try:
                fecha_obj = datetime.strptime(fecha_str, "%m/%d/%Y")
                fecha_formateada = fecha_obj.strftime("%Y-%m-%d")
            except:
                fecha_formateada = fecha_str
                
            equipos.append({
                "codigo": codigo,
                "descripcion": descripcion,
                "proxima_calibracion": fecha_formateada,
                "ubicacion": ubicacion,
                "status": status
            })
        return equipos
    except Exception as e:
        return []

if "app_iniciada" not in st.session_state:
    st.session_state["app_iniciada"] = True
    cargar_equipos.clear()

EQUIPMENT_DATA = cargar_equipos()

def verificar_equipos(dias_aviso=30):
    hoy = ahora_local().date()
    vencidos = []
    por_vencer = []
    
    for equipo in EQUIPMENT_DATA:
        if equipo.get("status") == "FUERA DE SERVICIO":
            continue
            
        try:
            fecha_cal = datetime.strptime(equipo["proxima_calibracion"], "%Y-%m-%d").date()
            dias_restantes = (fecha_cal - hoy).days
            
            if dias_restantes < 0:
                vencidos.append((equipo, dias_restantes))
            elif 0 <= dias_restantes <= dias_aviso:
                por_vencer.append((equipo, dias_restantes))
        except ValueError:
            pass
            
    return vencidos, por_vencer

st.title("Cálculos de tubos de perfileria")

equipos_global_vencidos, equipos_global_por_vencer = verificar_equipos(dias_aviso=7)
if equipos_global_vencidos or equipos_global_por_vencer:
    st.warning("⚠️ **ATENCIÓN:** Tienes equipos de medición vencidos o por vencer en los próximos 7 días. Revisa la pestaña de 'Equipos de medición'.")

REFERENCE_DATA_CPVC = {
    "CPVC-001": {"diam_min": 15.82, "diam_max": 15.98, "oval_max": 0.20, "esp_min": 1.40, "esp_max": 1.66},
    "CPVC-002": {"diam_min": 22.12, "diam_max": 22.28, "oval_max": 0.26, "esp_min": 1.65, "esp_max": 1.91},
    "CPVC-003": {"diam_min": 28.52, "diam_max": 28.68, "oval_max": 0.30, "esp_min": 2.12, "esp_max": 2.38},
    "CPVC-004": {"diam_min": 34.82, "diam_max": 34.98, "oval_max": 0.36, "esp_min": 3.18, "esp_max": 3.31},
    "CPVC-005": {"diam_min": 41.20, "diam_max": 41.40, "oval_max": 0.40, "esp_min": 3.76, "esp_max": 3.89},
    "CPVC-006": {"diam_min": 53.90, "diam_max": 54.10, "oval_max": 0.46, "esp_min": 4.90, "esp_max": 5.05},
}

REGLAS_TUBO = {
    "diam_min": 40.70, 
    "diam_max": 41.10, 
    "oval_max": 0.50, 
    "esp_min": 1.60, 
    "esp_max": 2.00
}

REFERENCE_DATA_PVC = {
    "Código 43038 (PVC-001)": {"diam_min": 21.20, "diam_max": 21.40, "oval_max": 0.40, "esp_min": 2.60, "esp_max": 2.80},
    "Código 43039 (PVC-002)": {"diam_min": 26.60, "diam_max": 26.80, "oval_max": 0.50, "esp_min": 2.70, "esp_max": 2.90},
    "Código 43040 (PVC-003)": {"diam_min": 33.30, "diam_max": 33.50, "oval_max": 0.50, "esp_min": 3.20, "esp_max": 3.40},
    "Código 45520 (PVC-004)": {"diam_min": 42.00, "diam_max": 42.30, "oval_max": 0.60, "esp_min": 3.40, "esp_max": 3.60},
    "Código 45521 (PVC-005)": {"diam_min": 48.10, "diam_max": 48.40, "oval_max": 0.60, "esp_min": 3.50, "esp_max": 3.70},
    "Código 45522 (PVC-006)": {"diam_min": 60.10, "diam_max": 60.50, "oval_max": 0.60, "esp_min": 3.70, "esp_max": 3.90},
}

REFERENCE_DATA_PVC_RD = {
    "Código 40081 (PVC-101)": {"diam_min": 21.20, "diam_max": 21.40, "oval_max": 0.50, "esp_min": 0.80, "esp_max": 1.10},
    "Código 40082 (PVC-102)": {"diam_min": 26.60, "diam_max": 26.80, "oval_max": 0.50, "esp_min": 1.20, "esp_max": 1.50},
    "Código 40083 (PVC-103)": {"diam_min": 33.30, "diam_max": 33.50, "oval_max": 0.50, "esp_min": 1.20, "esp_max": 1.50},
    "Código 40084 (PVC-104)": {"diam_min": 42.10, "diam_max": 42.30, "oval_max": 0.50, "esp_min": 1.30, "esp_max": 1.60},
    "Código 40085 (PVC-105)": {"diam_min": 48.10, "diam_max": 48.50, "oval_max": 0.50, "esp_min": 1.60, "esp_max": 1.90},
    "Código 40086 (PVC-106)": {"diam_min": 60.10, "diam_max": 60.50, "oval_max": 0.50, "esp_min": 2.00, "esp_max": 2.30},
}

REFERENCE_DATA_PPR = {
    "Código 49897 (CV-001)": {"diam_min": 20.00, "diam_max": 20.30, "oval_max": 1.20, "esp_min": 2.80, "esp_max": 3.10},
    "Código 49898 (CV-002)": {"diam_min": 25.00, "diam_max": 25.30, "oval_max": 1.20, "esp_min": 3.50, "esp_max": 3.80},
    "Código 49899 (CV-003)": {"diam_min": 32.00, "diam_max": 32.30, "oval_max": 1.30, "esp_min": 4.40, "esp_max": 4.70},
    "Código 45444 (CV-004)": {"diam_min": 40.00, "diam_max": 40.40, "oval_max": 1.40, "esp_min": 5.50, "esp_max": 5.90},
    "Código 45445 (CV-005)": {"diam_min": 50.00, "diam_max": 50.50, "oval_max": 1.40, "esp_min": 6.90, "esp_max": 7.40},
    "Código 45446 (CV-006)": {"diam_min": 63.00, "diam_max": 63.60, "oval_max": 1.60, "esp_min": 8.60, "esp_max": 9.10},
}

REFERENCE_DATA_CESPOL = {
    'Céspol 1-1/4"': {"diam_min": 32.00, "diam_max": 32.40, "oval_max": 0.50, "esp_min": 1.20, "esp_max": 1.60},
    'Céspol 1-1/2"': {"diam_min": 37.20, "diam_max": 37.60, "oval_max": 0.50, "esp_min": 1.30, "esp_max": 1.70},
}

# --- Especificaciones de Rafia (documento QDoc Truper, págs. 1-2) ---
# Calibre: peso por metro (g/m) de la muestra de 9 m. Denier: g/9000 m.
# La especificación depende solo de la trazabilidad (calibre): todos los
# códigos 2.2 comparten la misma, sin importar si es blanco o de color.
ESPEC_RAFIA = {
    "Rafia 2.2": {"codigos": "44492, 45032, 45037, 45031, 45033", "claves": "RAF-290, RAF-250, RAF-245, RAF-290C, RAF-250C", "gm_min": 2.11, "gm_max": 2.28, "den_min": 19008, "den_max": 20592},
    "Rafia 3": {"codigos": "40053", "claves": "RAF-345", "gm_min": 2.88, "gm_max": 3.12, "den_min": 25920, "den_max": 28080},
    "Rafia 3.8": {"codigos": "45038", "claves": "RAF-445", "gm_min": 3.65, "gm_max": 3.95, "den_min": 32832, "den_max": 35568},
    "Rafia 6": {"codigos": "40054", "claves": "RAF-645", "gm_min": 5.76, "gm_max": 6.24, "den_min": 51840, "den_max": 56160},
    "Rafia 8": {"codigos": "40062", "claves": "RAF-845", "gm_min": 7.68, "gm_max": 8.32, "den_min": 69120, "den_max": 74880},
}

def limpiar_campos(tab_key):
    keys_to_clear = []
    for key in ["d1", "d2", "d3", "d4", "e1", "e2", "e3", "e4"]:
        keys_to_clear.extend([key, f"int_{key}", f"man_{key}", f"chk_{key}"])
    for i in range(3):
        keys_to_clear.extend([f"ai_{i}", f"af_{i}", f"esp1_{i}", f"esp2_{i}"])
        
    for k in keys_to_clear:
        full_key = f"{k}_{tab_key}"
        if full_key in st.session_state:
            if full_key.startswith("chk_"):
                st.session_state[full_key] = False
            else:
                st.session_state[full_key] = None

def limpiar_rafia():
    if "peso_rafia" in st.session_state:
        st.session_state["peso_rafia"] = None
    if "trazabilidad_rafia" in st.session_state:
        st.session_state["trazabilidad_rafia"] = list(ESPEC_RAFIA.keys())[0]

def render_tab(reglas, tab_key, validar_espesor_individual=True, min_aplastamiento=None, nombre_tubo="Desconocido"):
    base_diam = int(reglas['diam_min'])
    base_esp = int(reglas['esp_min'])
    
    def create_input_card(label_str, id_str, base_val):
        val = None
        with st.container(border=True):
            modo_manual = st.checkbox(f"📏 **{label_str}** — Modo Libre", key=f"chk_{id_str}_{tab_key}")
                
            if not modo_manual:
                input_val = st.number_input(
                    f"🟢 Base: **{base_val}.**", 
                    value=None, 
                    format="%d", 
                    step=1, 
                    key=f"int_{id_str}_{tab_key}"
                )
                if input_val is not None:
                    # Redondear: 1 + 66/100 da 1.6600000000000001 y rechazaba
                    # contra máximo 1.66 aunque todas fueran el máximo.
                    val = round(base_val + (input_val / 100.0), 2)
            else:
                input_val = st.number_input(
                    f"Lectura completa (Flotante)", 
                    value=None, 
                    format="%.2f", 
                    step=0.01, 
                    key=f"man_{id_str}_{tab_key}"
                )
                if input_val is not None:
                    val = round(input_val, 2)
        return val

    col1, col2 = st.columns(2)

    with col1:
        st.markdown(f"#### Diámetros (Norma: {reglas['diam_min']:.2f} - {reglas['diam_max']:.2f} mm)")
            
        d1 = create_input_card("D1", "d1", base_diam)
        d2 = create_input_card("D2", "d2", base_diam)
        d3 = create_input_card("D3", "d3", base_diam)
        d4 = create_input_card("D4", "d4", base_diam)
        st.caption(f"Límite de Ovalidad: {reglas['oval_max']:.2f} mm")

    with col2:
        st.markdown(f"#### Espesores (Norma: {reglas['esp_min']:.2f} - {reglas['esp_max']:.2f} mm)")
            
        e1 = create_input_card("E1", "e1", base_esp)
        e2 = create_input_card("E2", "e2", base_esp)
        e3 = create_input_card("E3", "e3", base_esp)
        e4 = create_input_card("E4", "e4", base_esp)

    st.divider()
    
    aplastamiento_inputs = []
    if min_aplastamiento is not None:
        with st.expander(f"💥 Prueba de Aplastamiento (Mínimo requerido: > {min_aplastamiento}%)"):
            col_a1, col_a2, col_a3 = st.columns(3)
            for i, col in enumerate([col_a1, col_a2, col_a3]):
                with col:
                    with st.container(border=True):
                        st.markdown(f"**Probeta {i+1}**")
                        ai = st.number_input("Ai (Inicial)", value=None, format="%.2f", step=0.1, key=f"ai_{i}_{tab_key}")
                        af = st.number_input("AF (Final)", value=None, format="%.2f", step=0.1, key=f"af_{i}_{tab_key}")
                        esp1 = st.number_input("Esp1", value=None, format="%.2f", step=0.1, key=f"esp1_{i}_{tab_key}")
                        esp2 = st.number_input("Esp2", value=None, format="%.2f", step=0.1, key=f"esp2_{i}_{tab_key}")
                        if all(x is not None for x in [ai, af, esp1, esp2]) and ai > 0:
                            x_val = (af - esp1 - esp2) / ai
                            pct = (1 - x_val) * 100
                            aplastamiento_inputs.append(pct)
                            st.info(f"Resultado: {pct:.1f}%")
        st.divider()

    col_btns1, col_btns2 = st.columns([3, 1])
    with col_btns1:
        evaluar_btn = st.button("🚀 EVALUAR MEDIDAS", type="primary", use_container_width=True, key=f"btn_eval_{tab_key}")
    with col_btns2:
        st.button("🧹 Limpiar Todo", on_click=limpiar_campos, args=(tab_key,), use_container_width=True, key=f"btn_clean_{tab_key}")

    if evaluar_btn:
        diams_raw = [d1, d2, d3, d4]
        esps_raw = [e1, e2, e3, e4]
        
        diams_filled = [d for d in diams_raw if d is not None]
        esps_filled = [e for e in esps_raw if e is not None]
        
        hay_datos_principales = len(diams_filled) > 0 or len(esps_filled) > 0
        hay_aplastamiento = len(aplastamiento_inputs) > 0
        
        if not hay_datos_principales and not hay_aplastamiento:
            st.warning("⚠️ No has ingresado ninguna medición para evaluar.")
        else:
            fallos = []
            prom_diam = None
            ovalidad = None
            prom_esp = None
            
            if len(diams_filled) > 0:
                if len(diams_filled) < 4:
                    fallos.append("⚠️ Faltan datos de Diámetro para realizar la evaluación de diámetros.")
                else:
                    # Redondear a 2 decimales antes de comparar: lo que se
                    # muestra es lo que se evalúa (si no, un promedio de
                    # 25.3025 se ve 25.30 pero rechaza contra máximo 25.30).
                    prom_diam = round(sum(diams_filled) / len(diams_filled), 2)
                    min_diam = min(diams_filled)
                    max_diam = max(diams_filled)
                    ovalidad = round(max(abs(max_diam - prom_diam), abs(min_diam - prom_diam)), 2)
                    
                    if not (reglas["diam_min"] <= prom_diam <= reglas["diam_max"]):
                        fallos.append(f"**Diámetro Promedio** ({prom_diam:.2f} mm) fuera de rango ({reglas['diam_min']:.2f} a {reglas['diam_max']:.2f})")
                    if ovalidad > reglas["oval_max"]:
                        fallos.append(f"**Ovalidad** ({ovalidad:.2f} mm) excede límite ({reglas['oval_max']:.2f} mm)")
                        
            if len(esps_filled) > 0:
                if len(esps_filled) < 4:
                    fallos.append("⚠️ Faltan datos de Espesor para realizar la evaluación de espesores.")
                else:
                    prom_esp = round(sum(esps_filled) / len(esps_filled), 2)
                    
                    if not (reglas["esp_min"] <= prom_esp <= reglas["esp_max"]):
                        fallos.append(f"**Espesor Promedio** ({prom_esp:.2f} mm) fuera de rango ({reglas['esp_min']:.2f} a {reglas['esp_max']:.2f})")
                        
                    if validar_espesor_individual:
                        for i, esp in enumerate(esps_filled):
                            if not (reglas["esp_min"] <= esp <= reglas["esp_max"]):
                                fallos.append(f"**Espesor {i+1} individual** ({esp:.2f} mm) crítico fuera de rango ({reglas['esp_min']:.2f} a {reglas['esp_max']:.2f})")
                                
            prom_aplastamiento = None
            if min_aplastamiento is not None:
                if len(aplastamiento_inputs) > 0:
                    if len(aplastamiento_inputs) < 3:
                        fallos.append("⚠️ Faltan datos en la prueba de Aplastamiento (requiere 3 probetas).")
                    else:
                        prom_aplastamiento = sum(aplastamiento_inputs) / len(aplastamiento_inputs)
                        if prom_aplastamiento <= min_aplastamiento:
                            fallos.append(f"**Aplastamiento Promedio** ({prom_aplastamiento:.1f}%) no cumple el mínimo requerido (> {min_aplastamiento}%).")
                        for i, pct in enumerate(aplastamiento_inputs):
                            if pct <= min_aplastamiento:
                                fallos.append(f"**Aplastamiento Probeta {i+1}** ({pct:.1f}%) no cumple el mínimo requerido (> {min_aplastamiento}%).")
                            
            st.divider()
            st.write("### 📝 Datos Calculados")
            
            cols = st.columns(4)
            if prom_diam is not None:
                cols[0].metric("Diámetro Promedio", f"{prom_diam:.2f} mm")
                cols[1].metric("Ovalidad Calculada", f"{ovalidad:.2f} mm")
            if prom_esp is not None:
                cols[2].metric("Espesor Promedio", f"{prom_esp:.2f} mm")
            if prom_aplastamiento is not None:
                cols[3].metric("Aplastamiento Prom.", f"{prom_aplastamiento:.1f}%")

            dictamen_final = "RECHAZADO" if fallos else "PASADO"
            if fallos:
                st.error("<div class='big-title'>RECHAZADO</div>", icon="🚫")
                st.error("#### Motivos de Falla:")
                for fallo in fallos:
                    st.markdown(f"- ❌ {fallo}")
            else:
                st.success("<div class='big-title'>PASADO</div>", icon="✅")
                st.success("✨ ¡Excelente! Las mediciones evaluadas cumplen con la norma.")
                
            datos_registro = {
                "fecha": ahora_local().strftime("%d/%m/%Y"),
                "hora": ahora_local().strftime("%H:%M:%S"),
                "tipo": tab_key.upper(),
                "clave": nombre_tubo,
                "prom_diam": f"{prom_diam:.2f}" if prom_diam is not None else "NA",
                "ovalidad": f"{ovalidad:.2f}" if ovalidad is not None else "NA",
                "prom_esp": f"{prom_esp:.2f}" if prom_esp is not None else "NA",
                "aplastamiento": f"{prom_aplastamiento:.1f}%" if prom_aplastamiento is not None else "NA",
                "resultado": dictamen_final,
                "motivos": " | ".join(fallos).replace("**", "") if fallos else "Ninguno"
            }
            threading.Thread(target=enviar_app_google_sheets, args=(datos_registro,)).start()

# --- Tab Layout ---
tab_cpvc, tab_estante, tab_pvc, tab_pvc_rd, tab_ppr, tab_cespol, tab_rafia, tab_equipos, tab_entrega_turno, tab_pruebas, tab_revision_lpt = st.tabs([
    "CPVC", "Tubo de Estante", "PVC Cédula 40", "PVC RD", "PPR", "Tubo de Céspol", "Rafia", "Equipos de medición", "📝 Entrega de Turno", "🧪 Pruebas mensuales", "🔎 Revisión LPT"
])

with tab_cpvc:
    clave = st.selectbox("📌 Seleccione Clave:", list(REFERENCE_DATA_CPVC.keys()), key="sel_cpvc")
    st.divider()
    render_tab(REFERENCE_DATA_CPVC[clave], "cpvc", min_aplastamiento=80, nombre_tubo=clave)

with tab_estante:
    st.markdown("#### 📌 Especificaciones Fijas: Tubo de Estante")
    st.divider()
    render_tab(REGLAS_TUBO, "tubo", nombre_tubo="Tubo de Estante")

with tab_pvc:
    clave_pvc = st.selectbox("📌 Seleccione Clave:", list(REFERENCE_DATA_PVC.keys()), key="sel_pvc")
    st.divider()
    render_tab(REFERENCE_DATA_PVC[clave_pvc], "pvc", min_aplastamiento=60, nombre_tubo=clave_pvc)

with tab_pvc_rd:
    clave_pvc_rd = st.selectbox("📌 Seleccione Clave:", list(REFERENCE_DATA_PVC_RD.keys()), key="sel_pvc_rd")
    st.divider()
    render_tab(REFERENCE_DATA_PVC_RD[clave_pvc_rd], "pvc_rd", min_aplastamiento=80, nombre_tubo=clave_pvc_rd)

with tab_ppr:
    clave_ppr = st.selectbox("📌 Seleccione Clave:", list(REFERENCE_DATA_PPR.keys()), key="sel_ppr")
    st.divider()
    render_tab(REFERENCE_DATA_PPR[clave_ppr], "ppr", validar_espesor_individual=False, nombre_tubo=clave_ppr)

with tab_cespol:
    clave_cespol = st.selectbox("📌 Seleccione Clave:", list(REFERENCE_DATA_CESPOL.keys()), key="sel_cespol")
    st.divider()
    render_tab(REFERENCE_DATA_CESPOL[clave_cespol], "cespol", nombre_tubo=clave_cespol)

with tab_rafia:
    st.markdown("#### 📌 Especificaciones de Rafia")
    st.divider()

    trazabilidad_rafia = st.selectbox("📌 Seleccione Trazabilidad:", list(ESPEC_RAFIA.keys()), key="trazabilidad_rafia")
    espec = ESPEC_RAFIA[trazabilidad_rafia]

    col_raf_in, col_space = st.columns([1, 1])
    with col_raf_in:
        peso_rafia = st.number_input("Ingresar Peso (g) — muestra de 9 m", value=None, format="%.2f", step=0.1, key="peso_rafia")

    col_btns1, col_btns2 = st.columns([3, 1])
    with col_btns1:
        evaluar_rafia_btn = st.button("🚀 CALCULAR", type="primary", use_container_width=True, key="btn_eval_rafia")
    with col_btns2:
        st.button("🧹 Limpiar Todo", on_click=limpiar_rafia, use_container_width=True, key="btn_clean_rafia")

    if evaluar_rafia_btn:
        if peso_rafia is not None and peso_rafia > 0:
            # Redondear antes de comparar, igual que en tubos
            peso_por_metro = round(peso_rafia / 9, 2)
            denier = round(peso_por_metro * 9000)

            gm_ok = espec["gm_min"] <= peso_por_metro <= espec["gm_max"]
            den_ok = espec["den_min"] <= denier <= espec["den_max"]
            resultado_rafia = "PASADO" if (gm_ok and den_ok) else "RECHAZADO"
            motivos_rafia = []
            if not gm_ok:
                motivos_rafia.append("calibre fuera de rango")
            if not den_ok:
                motivos_rafia.append("denier fuera de rango")

            # Registrar la medición en la base (hoja "Rafia"), como los tubos
            datos_rafia = {
                "fecha": ahora_local().strftime("%d/%m/%Y"),
                "hora": ahora_local().strftime("%H:%M:%S"),
                "trazabilidad": trazabilidad_rafia,
                "peso_muestra": f"{peso_rafia:.2f}",
                "peso_por_metro": f"{peso_por_metro:.2f}",
                "denier": f"{denier:.0f}",
                "resultado": resultado_rafia,
                "motivos": " | ".join(motivos_rafia) if motivos_rafia else "Ninguno"
            }
            threading.Thread(target=enviar_rafia, args=(datos_rafia,)).start()

            st.divider()
            st.write("### 📝 Resultados Calculados")

            c1, c2 = st.columns(2)
            with c1:
                st.markdown(f"<div class='rafia-card'><div class='rafia-title'>Peso por metro (g/m)</div><div class='rafia-value'>{peso_por_metro:.2f}</div></div>", unsafe_allow_html=True)
            with c2:
                st.markdown(f"<div class='rafia-card'><div class='rafia-title'>Denier</div><div class='rafia-value'>{denier:.0f}</div></div>", unsafe_allow_html=True)

            st.write(f"**Calibre:** {peso_por_metro:.2f} g/m — Especificación {espec['gm_min']:.2f} – {espec['gm_max']:.2f} g/m {'✅' if gm_ok else '❌'}")
            st.write(f"**Denier:** {denier:,.0f} — Especificación {espec['den_min']:,} – {espec['den_max']:,} g/9000 m {'✅' if den_ok else '❌'}")

            if resultado_rafia == "PASADO":
                st.success(f"✅ **{trazabilidad_rafia} — PASADO**")
            else:
                st.error(f"❌ **{trazabilidad_rafia} — RECHAZADO** ({', '.join(motivos_rafia)})")
        else:
            st.warning("⚠️ Ingresa un peso válido para calcular.")

    with st.expander("📋 Ver tabla completa de especificaciones"):
        st.dataframe(
            pd.DataFrame([
                {"Trazabilidad": k, "Códigos": v["codigos"], "Claves": v["claves"],
                 "Calibre (g/m)": f"{v['gm_min']:.2f} – {v['gm_max']:.2f}",
                 "Denier (g/9000 m)": f"{v['den_min']:,} – {v['den_max']:,}"}
                for k, v in ESPEC_RAFIA.items()
            ]),
            use_container_width=True, hide_index=True,
        )

with tab_equipos:
    st.header("Control de Equipos de Medición")
    
    vencidos_tot, por_vencer_tot = verificar_equipos(dias_aviso=30)
    msg = "*Reporte de Equipos - Control de Calidad*\n"
    if vencidos_tot:
        msg += "\n*🔴 Equipos Vencidos:*\n"
        for eq, _ in vencidos_tot:
            msg += f"- {eq['descripcion']} ({eq['codigo']}) - Venció: {eq['proxima_calibracion']}\n"
    if por_vencer_tot:
        msg += "\n*🟡 Equipos por Vencer:*\n"
        for eq, _ in por_vencer_tot:
            msg += f"- {eq['descripcion']} ({eq['codigo']}) - Vence: {eq['proxima_calibracion']}\n"
    if not vencidos_tot and not por_vencer_tot:
        msg += "\n✅ Todos los equipos están al día."
        
    numero_jefe = "525570708905"
    wa_link = f"https://wa.me/{numero_jefe}?text={urllib.parse.quote(msg)}"

    es_lunes = ahora_local().weekday() == 0
    falta_enviar = "wa_enviado_hoy" not in st.session_state or st.session_state["wa_enviado_hoy"] != ahora_local().date()

    if es_lunes and falta_enviar:
        st.info("📅 **RECORDATORIO:** Es Lunes. No olvides enviar el reporte de equipos de esta semana.")
        col_wa1, col_wa2 = st.columns([2, 1])
        with col_wa1:
            st.markdown(f'<a href="{wa_link}" target="_blank" style="display: inline-block; padding: 12px 24px; background-color: #25D366; color: white; text-align: center; text-decoration: none; font-size: 16px; border-radius: 8px; font-weight: bold; width: 100%;">📲 Abrir WhatsApp y Enviar Reporte</a>', unsafe_allow_html=True)
        with col_wa2:
            if st.button("✅ Marcar como Enviado", use_container_width=True):
                st.session_state["wa_enviado_hoy"] = ahora_local().date()
                st.rerun()
        st.markdown("---")
    else:
        st.markdown(f'<a href="{wa_link}" target="_blank" style="display: inline-block; padding: 10px 20px; background-color: #128C7E; color: white; text-align: center; text-decoration: none; font-size: 14px; border-radius: 6px; font-weight: bold;">📤 Enviar Reporte Manualmente</a>', unsafe_allow_html=True)
        st.markdown("<br>", unsafe_allow_html=True)
    
    vencidos, por_vencer = verificar_equipos(dias_aviso=30)
    if vencidos or por_vencer:
        total_alertas = len(vencidos) + len(por_vencer)
        with st.container():
            st.subheader(f"🔔 Alertas ({total_alertas})")
            if vencidos:
                for eq, dias in vencidos:
                    st.error(f"🔴 **VENCIDO ({abs(dias)} días):** {eq['descripcion']} ({eq['codigo']}) - Venció el {eq['proxima_calibracion']}")
            if por_vencer:
                for eq, dias in por_vencer:
                    st.warning(f"🟡 **POR VENCER (en {dias} días):** {eq['descripcion']} ({eq['codigo']}) - Vence el {eq['proxima_calibracion']}")
    else:
        st.success("✅ Todos los equipos activos están al día con su calibración.")
        
    st.markdown("---")
    st.subheader("Inventario de Equipos")
    
    df_equipos = pd.DataFrame(EQUIPMENT_DATA)
    if not df_equipos.empty:
        df_equipos.columns = ["Código", "Descripción", "Próxima Calibración", "Ubicación", "Status"]
    
    st.dataframe(df_equipos, use_container_width=True, hide_index=True)

# =============================================================
# PESTAÑA: ENTREGA DE TURNO (12 Puntos Oficiales)
# =============================================================
with tab_entrega_turno:
    st.header("📝 Cuestionario de Entrega de Turno")
    st.markdown("Completa **todos los campos obligatorios (\*)** antes de enviar. Los datos quedan registrados automáticamente.")
    st.divider()

    errores = []

    # ── 1. NOMBRE DE QUIÉN ENTREGA ────────────────────────────
    st.markdown("**1. Nombre de quién entrega \\***")
    nombre = st.radio(
        "Selecciona tu nombre",
        ["Aarón", "Alan", "Luis", "Jorge", "Paola", "Lizbeth", "Emir", "Yesenia", "Genaro", "Miguel", "Diego", "Jesús"],
        horizontal=True, index=None, key="et_nombre", label_visibility="collapsed"
    )
    if not nombre:
        errores.append("1. Nombre de quién entrega")

    st.divider()

    # ── 2. TURNO QUE SE ENTREGA ───────────────────────────────
    st.markdown("**2. Turno que se entrega \\***")
    turno = st.radio(
        "Selecciona el turno",
        ["Primer Turno", "Segundo Turno", "4D05", "4D06"],
        horizontal=True, index=None, key="et_turno", label_visibility="collapsed"
    )
    if not turno:
        errores.append("2. Turno que se entrega")

    st.divider()

    # ── 3. ÁREA O PROCESOS ────────────────────────────────────
    st.markdown("**3. Área o procesos \\***")
    area = st.radio(
        "Selecciona el área",
        ["CPVC / Estante / Carretes", "PPR / Rafia", "PVC / Canaleta / Trenzado"],
        horizontal=True, index=None, key="et_area", label_visibility="collapsed"
    )
    if not area:
        errores.append("3. Área o procesos")

    st.divider()

    # ── 4. CONDICIONADOS ABIERTOS ─────────────────────────────
    st.markdown("**4. Condicionados abiertos — Código y ubicación \\***")
    condicionados = st.text_input("Escriba su respuesta", placeholder="Ej: COND-045 — Área de cuarentena L2", key="et_condicionados")
    if not condicionados.strip():
        errores.append("4. Condicionados abiertos")

    st.divider()

    # ── 5. DESVIACIONES ACTIVAS ───────────────────────────────
    st.markdown("**5. Desviaciones activas** *(Semanal — solo aplica 1T)*")
    desviaciones = st.text_input("Escriba su respuesta", placeholder="Ej: DEV-012 activa desde el lunes", key="et_desviaciones")

    st.divider()

    # ── 6. INSTRUMENTOS DE MEDICIÓN ───────────────────────────
    st.markdown("**6. Instrumentos de medición \\*** *(Diario)*")
    df_instrumentos = pd.DataFrame({
        "Inspector": ["Inspector 1", "Inspector 2", "Inspector 3"],
        "Área Asignada": ["CPVC / Carretes / Estante", "PPR / Rafia", "PVC / Canaleta / Trenzado"],
        "Calibrador Vernier": ["IP-ACP17-068", "IP-ACP17-062", "IP-ACP17-001"],
        "Calibrador garganta": ["IP-ACP7E-051", "IP-ACP17-016", "IP-ACP17-050"],
        "Flexómetro": ["IP-ACP17-063", "IP-ACP17-066", "IP-ACP17-004"],
    })
    st.dataframe(df_instrumentos, use_container_width=True, hide_index=True)

    st.markdown("**¿Qué inspector entrega el turno?** *")
    inspector_entrega = st.radio(
        "Selecciona el inspector que entrega",
        ["Inspector 1", "Inspector 2", "Inspector 3"],
        horizontal=True, index=None, key="et_inspector_entrega", label_visibility="collapsed"
    )
    if not inspector_entrega:
        errores.append("6. Inspector que entrega el turno")

    st.markdown("**Estado general de los instrumentos del inspector que entrega** *")

    inspectores_data = {}
    inspectores_nombres = ["Inspector 1", "Inspector 2", "Inspector 3"]

    if inspector_entrega:
        estado_insp = st.radio(
            f"Estado para {inspector_entrega}",
            ["OK", "NOK", "Otras"],
            horizontal=True, index=None, key=f"et_estado_{inspector_entrega}"
        )

        obs_insp = ""
        archivo_insp = None

        if estado_insp in ["NOK", "Otras"]:
            obs_insp = st.text_input(f"Observaciones / Detalle para {inspector_entrega}", key=f"et_obs_{inspector_entrega}")
            archivo_insp = st.file_uploader(
                f"Cargar archivo / foto de evidencia para {inspector_entrega} (puedes elegir varias a la vez)",
                type=["png", "jpg", "jpeg", "pdf", "heic", "heif"],
                accept_multiple_files=True,
                key=f"et_arch_{inspector_entrega}"
            )
            if archivo_insp:
                st.success(f"✔ Archivos cargados: {', '.join(a.name for a in archivo_insp)}")

        if not estado_insp:
            errores.append(f"6. Instrumentos de medición ({inspector_entrega})")

        inspectores_data[inspector_entrega] = {
            "estado": estado_insp,
            "observaciones": obs_insp,
            "archivo": archivo_insp
        }

    for insp in inspectores_nombres:
        if insp != inspector_entrega:
            inspectores_data[insp] = {
                "estado": "No aplica",
                "observaciones": "",
                "archivo": None
            }

    st.divider()

    # ── 7. CARGA DE ARCHIVO DE INSTRUMENTOS (SEMANAL 2T) ───────
    st.markdown("**7. Cargar archivo con etiquetas visibles y en buen estado de los instrumentos de medición** *(Semanal, APLICA SOLO 2T)*")
    archivo_instrumentos = st.file_uploader(
        "Subir archivo de instrumentos (puedes elegir varias fotos a la vez)",
        type=["png", "jpg", "jpeg", "pdf", "heic", "heif"],
        accept_multiple_files=True,
        key="et_arch_inst"
    )
    if archivo_instrumentos:
        st.success(f"✔ Archivos cargados: {', '.join(a.name for a in archivo_instrumentos)}")

    st.divider()

    # ── 8. MASTERS EN BUEN ESTADO ────────────────────────────
    # Semanal (aplica solo 2T): no es obligatoria
    st.markdown("**8. Masters en buen estado** *(Semanal, APLICA SOLO 2T)*")
    masters = st.radio(
        "Estado de masters",
        ["OK", "NOK", "Otras"],
        horizontal=True, index=None, key="et_masters"
    )
    masters_obs = ""
    if masters == "Otras":
        masters_obs = st.text_input("Especifique el estado de los masters", key="et_masters_obs")

    st.divider()

    # ── 9. TARIMAS PRELIBERADAS / SIN LIBERAR ────────────────
    st.markdown("**9. Número de tarimas preliberadas y/o sin liberar que se dejan pendientes \\***")
    tarimas = st.text_input("Escriba su respuesta", placeholder="Ej: 3 tarimas en L2", key="et_tarimas")
    if not tarimas.strip():
        errores.append("9. Número de tarimas pendientes")

    st.divider()

    # ── 10. SEGUIMIENTO 5'S ───────────────────────────────────
    st.markdown("**10. Seguimiento 5's (Cargar archivo del área libre de muestras y/o scrap) \\*** *(Diario)*")
    archivo_5s = st.file_uploader(
        "Subir archivo 5's (puedes elegir varias fotos a la vez)",
        type=["png", "jpg", "jpeg", "pdf", "heic", "heif"],
        accept_multiple_files=True,
        key="et_arch_5s"
    )
    if archivo_5s:
        st.success(f"✔ Archivos cargados: {', '.join(a.name for a in archivo_5s)}")

    st.divider()

    # ── 11. ÁREA DE CUARENTENA ────────────────────────────────
    st.markdown("**11. Área de cuarentena (Cargar archivo del área de cuarentena correspondiente libre de obstáculos) \\***")
    df_cuarentena = pd.DataFrame({
        "Inspector": ["Inspector 1 (CPVC / Carretes / Estante)", "Inspector 2 (PPR / Rafia)", "Inspector 3 (PVC / Canaleta / Trenzado)"],
        "Área Correspondiente": ["Área Estante", "Área Cuerda y Rafia", "Área Canaleta y Perfilería"]
    })
    st.dataframe(df_cuarentena, use_container_width=True, hide_index=True)

    archivo_cuarentena = st.file_uploader(
        "Subir archivo cuarentena (puedes elegir varias fotos a la vez)",
        type=["png", "jpg", "jpeg", "pdf", "heic", "heif"],
        accept_multiple_files=True,
        key="et_arch_cuarentena"
    )
    if archivo_cuarentena:
        st.success(f"✔ Archivos cargados: {', '.join(a.name for a in archivo_cuarentena)}")

    st.divider()

    # ── 12. OBSERVACIONES ─────────────────────────────────────
    st.markdown("**12. Observaciones \\***")
    observaciones = st.text_area("Escriba su respuesta", placeholder="Comentarios finales...", key="et_observaciones")
    if not observaciones.strip():
        errores.append("12. Observaciones")

    st.divider()

    # ── BOTÓN DE ENVÍO ────────────────────────────────────────
    if st.button("🚀 Enviar Cuestionario de Turno", type="primary", use_container_width=True):
        if errores:
            st.error("⚠️ Faltan los siguientes campos obligatorios por responder:")
            for err in set(errores):
                st.markdown(f"- ❌ {err}")
        else:
            # Reusar fecha/hora si es reintento del mismo envío, para que el
            # servidor lo reconozca como duplicado y no registre dos veces.
            _pendiente = st.session_state.get("et_envio_pendiente")
            if _pendiente and _pendiente.get("nombre") == nombre:
                _fecha, _hora = _pendiente["fecha"], _pendiente["hora"]
            else:
                _fecha = ahora_local().strftime("%d/%m/%Y")
                _hora = ahora_local().strftime("%H:%M:%S")
            datos_cuestionario = {
                "fecha": _fecha,
                "hora": _hora,
                "tipo": "ENTREGA_TURNO",
                "nombre": nombre,
                "turno": turno,
                "area": area,
                "condicionados": condicionados,
                "desviaciones": desviaciones,
                "instrumentos_inspector_1": f"{inspectores_data['Inspector 1']['estado']} - {inspectores_data['Inspector 1']['observaciones']}",
                "instrumentos_inspector_2": f"{inspectores_data['Inspector 2']['estado']} - {inspectores_data['Inspector 2']['observaciones']}",
                "instrumentos_inspector_3": f"{inspectores_data['Inspector 3']['estado']} - {inspectores_data['Inspector 3']['observaciones']}",
                "masters": (masters if masters != "Otras" else f"Otras: {masters_obs}") if masters else "No aplica",
                "tarimas": tarimas,
                "observaciones": observaciones
            }
            fotos = []
            fotos_fallidas = []
            archivo_insp_entrega = inspectores_data.get(inspector_entrega, {}).get("archivo") if inspector_entrega else None
            for _archivos, _punto in [
                (archivo_insp_entrega, "6. Instrumentos " + str(inspector_entrega)),
                (archivo_instrumentos, "7. Archivo de instrumentos"),
                (archivo_5s, "10. Seguimiento 5's"),
                (archivo_cuarentena, "11. Área de cuarentena"),
            ]:
                _ok, _fall = fotos_de_detalle(_archivos, _punto)
                fotos += _ok
                fotos_fallidas += _fall
            if fotos_fallidas:
                st.warning(
                    "⚠️ No se pudieron cargar estas fotos (formato no compatible): "
                    + ", ".join(fotos_fallidas)
                    + ". Intenta con fotos JPG o PNG."
                )
            datos_fotos = dict(datos_cuestionario)
            datos_fotos["inspector_entrega"] = inspector_entrega
            datos_fotos["fotos"] = fotos
            # Enviar esperando confirmación: el mensaje verde solo sale si la
            # base confirmó el registro. Si falla, se avisa para reintentar
            # sin cerrar la app (antes se perdían entregas en silencio).
            with st.spinner("Enviando entrega y esperando confirmación de la base… no cierres la app"):
                ok_cuestionario = enviar_app_google_sheets(datos_cuestionario)
                resultado_fotos = enviar_fotos_entrega(datos_fotos)
            if ok_cuestionario and resultado_fotos.get("ok"):
                st.session_state.pop("et_envio_pendiente", None)
                st.success("✨ ¡Cuestionario de Entrega de Turno enviado y confirmado en la base!")
            else:
                st.session_state["et_envio_pendiente"] = {
                    "nombre": nombre, "fecha": _fecha, "hora": _hora,
                }
                st.error(
                    "❌ La entrega NO se confirmó en la base. No cierres la app: "
                    "revisa tu conexión y vuelve a presionar Enviar. "
                    "Tus respuestas siguen aquí y no se duplicará el registro."
                )

# =============================================================
# PESTAÑA: PRUEBAS MENSUALES (genera el PDF FO-ACP-090 Rev. 1)
# =============================================================
with tab_pruebas:
    st.header("🧪 Pruebas mensuales — Formato FO-ACP-090 Rev. 1")
    st.markdown("Selecciona el código y todo se llena solo. Solo confirma tu nombre, los resultados y sube las fotos de evidencia para descargar el formato en PDF.")
    st.caption("Formato FO-ACP-090 según cantidad de muestras: 2, 3 o 5 probetas.")

    if not PRUEBAS_MENSUALES or generar_pdf_prueba is None:
        st.error("⚠️ No se pudo cargar el catálogo de pruebas o el generador PDF. Revisa que los archivos catalogo_pruebas.py y generar_formato.py estén en el repositorio (y que LibreOffice esté instalado).")
    else:
        # Inspectores actuales (lista enviada por Juan el 2026-11-20)
        INSPECTORES_PM = [
            ("Ing. Luis Trujillo", "luis_trujillo"),
            ("Ing. Aaron E. Limon López", "aaron_limon"),
            ("Ing. Alan Uriel Meyai Vite", "alan_meyai"),
            ("Ing. Lizbeth García Ramirez", "lizbeth_garcia"),
            ("Ing. Paola Citlalli Luna Arteaga", "paola_luna"),
            ("Ing. Jesus Martinez Sanchez", "jesus_martinez"),
            ("Ing. Miguel Norberto Rodriguez Martinez", "miguel_rodriguez"),
            ("Ing. Yesenia Hernandez De Jesus", "yesenia_hernandez"),
            ("Ing. Jorge Luis Henkel", "jorge_henkel"),
            ("Ing. Genaro Vega", "genaro_vega"),
            ("Ing. Juan Diego Hernández Rueda", "juan"),
            ("Ing. Emir Alexis Navarro Castillo", "emir_navarro"),
        ]

        def _etiqueta_prueba(p):
            return f"{p['clave']} — {p['prueba']} (código {p['codigo']})"

        # Filtro por inspector asignado (base de asignadas) o catálogo completo
        nombres_asignados = sorted({a["inspector"] for a in ASIGNACIONES_PRUEBAS})
        pm_filtro = st.selectbox(
            "👤 Pruebas asignadas a",
            ["Todas las pruebas"] + nombres_asignados,
            key="pm_filtro_inspector",
        )
        def _norm_pm(t):
            import unicodedata as _ud, re as _re
            t = _ud.normalize("NFKD", str(t or "")).encode("ascii", "ignore").decode().lower()
            return _re.sub(r"[^a-z0-9]+", " ", t).strip()
        def _canon_pm(t):
            t = _norm_pm(t)
            for _k in ("ataque quimico", "reversion termica", "termofusion", "hidrostatica", "montaje", "rigidez", "degradacion", "impacto", "tension"):
                if _k in t:
                    return _k
            return t
        def _clave_pm(codigo, prueba):
            return (str(codigo).replace(" ", ""), _canon_pm(prueba))
        if pm_filtro == "Todas las pruebas":
            indices_pm = list(range(len(PRUEBAS_MENSUALES)))
            asignacion_sel = None
        else:
            asignaciones_insp = [a for a in ASIGNACIONES_PRUEBAS if a["inspector"] == pm_filtro]
            indices_pm = []
            for a in asignaciones_insp:
                for i, p in enumerate(PRUEBAS_MENSUALES):
                    if _clave_pm(p["codigo"], p["prueba"]) == _clave_pm(a["codigo"], a["prueba"]):
                        indices_pm.append(i)
                        break
            asignacion_sel = asignaciones_insp
        idx_prueba = st.selectbox(
            "📌 Selecciona el código de la prueba",
            indices_pm,
            format_func=lambda i: _etiqueta_prueba(PRUEBAS_MENSUALES[i]),
            key="pm_prueba",
        )
        prueba_sel = PRUEBAS_MENSUALES[idx_prueba]
        # Frecuencia de la asignación elegida, si aplica
        pm_frecuencia_asignada = None
        if asignacion_sel:
            for a in asignacion_sel:
                if _clave_pm(a["codigo"], a["prueba"]) == _clave_pm(prueba_sel["codigo"], prueba_sel["prueba"]):
                    pm_frecuencia_asignada = a["frecuencia"]
                    break

        st.markdown("**Datos de la prueba** *(se llenan solos al elegir el código)*")
        col_a, col_b = st.columns(2)
        with col_a:
            st.markdown(f"**Código:** {prueba_sel['codigo']}")
            st.markdown(f"**Clave:** {prueba_sel['clave']}")
            st.markdown(f"**Prueba:** {prueba_sel['prueba']}")
        with col_b:
            st.markdown(f"**Planta:** {prueba_sel['planta']}")
            st.markdown(f"**Cantidad de muestras:** {prueba_sel['muestras']}")
            _opciones_per = ["Mensual", "Trimestral", "Semanal", "Quincenal"]
            pm_periodicidad = st.selectbox(
                "Periodicidad de la prueba", _opciones_per,
                index=_opciones_per.index(pm_frecuencia_asignada) if pm_frecuencia_asignada in _opciones_per else 0,
                key="pm_periodicidad",
            )

        st.markdown(f"**Característica:** {prueba_sel['caracteristica']}")
        st.markdown(f"**Especificación:** {prueba_sel['especificacion']}")

        st.divider()
        st.markdown("**Tu evaluación** *(solo tu nombre, los resultados y las fotos)*")
        col_f, col_i = st.columns(2)
        with col_f:
            pm_fecha = st.date_input("Fecha de evaluación", value=ahora_local().date(), key="pm_fecha")
        with col_i:
            # Si se filtró por inspector, el responsable es ese mismo inspector
            if pm_filtro != "Todas las pruebas" and st.session_state.get("_pm_filtro_prev") != pm_filtro:
                for _i, (_nombre, _key) in enumerate(INSPECTORES_PM):
                    if _norm_pm(_nombre).replace("ing ", "", 1) == _norm_pm(pm_filtro):
                        st.session_state["pm_inspector"] = _i
                        break
            st.session_state["_pm_filtro_prev"] = pm_filtro
            pm_inspector_idx = st.selectbox(
                "Responsable de evaluación",
                list(range(len(INSPECTORES_PM))),
                format_func=lambda i: INSPECTORES_PM[i][0],
                key="pm_inspector",
            )
        pm_responsable, pm_inspector_key = INSPECTORES_PM[pm_inspector_idx]

        st.divider()
        st.markdown("**Resultados de las muestras** *(escribe OK, o NO OK con el tiempo/detalle, p. ej. `NO OK 17:40`)*")
        import re as _re_pm
        _m_num = _re_pm.search(r"\d+", str(prueba_sel.get("muestras", "3")))
        n_muestras = max(1, min(5, int(_m_num.group()))) if _m_num else 3
        cols_m = st.columns(n_muestras)
        valores_pm = []
        for _i in range(n_muestras):
            with cols_m[_i]:
                valores_pm.append(st.text_input(
                    f"M{_i + 1}", value="OK", key=f"pm_m{_i + 1}").strip())
        alguno_no_ok = any("NO" in v.upper() and "OK" in v.upper() for v in valores_pm if v)
        resultado_sugerido = "NO CUMPLE" if alguno_no_ok else "CUMPLE"

        pm_resultado = st.selectbox(
            "Resultado", ["CUMPLE", "NO CUMPLE"],
            index=0 if resultado_sugerido == "CUMPLE" else 1, key="pm_resultado",
        )
        conforme_sugerido = pm_resultado == "CUMPLE"
        pm_conforme = st.radio(
            "Conclusión", ["Conforme", "No Conforme"],
            index=0 if conforme_sugerido else 1, horizontal=True, key="pm_conforme",
        )

        if "pm_observaciones" not in st.session_state:
            st.session_state["pm_observaciones"] = "NA"
        pm_observaciones = st.text_area("Observaciones generales", key="pm_observaciones", height=90)

        st.divider()
        st.markdown("**Evidencia de evaluación** *(fotos de la prueba; puedes elegir varias a la vez)*")
        pm_fotos = st.file_uploader(
            "Subir fotos de evidencia",
            type=["png", "jpg", "jpeg", "heic", "heif", "webp"],
            accept_multiple_files=True,
            key="pm_fotos",
        )
        pm_fotos_ordenadas = list(pm_fotos or [])
        if pm_fotos:
            st.success(f"✔ Fotos cargadas: {len(pm_fotos)}")
            st.markdown(
                "Las fotos salen en el PDF **de izquierda a derecha** en el orden de abajo. "
                "Si el teléfono las cargó al revés, cambia el número de posición de cada una:"
            )
            posiciones = []
            cols_fotos = st.columns(min(len(pm_fotos), 5))
            for i, arch in enumerate(pm_fotos):
                with cols_fotos[i % len(cols_fotos)]:
                    try:
                        st.image(arch, caption=f"Foto {i + 1}", use_container_width=True)
                    except Exception:
                        st.caption(f"Foto {i + 1}: {getattr(arch, 'name', '')}")
                    posiciones.append(st.selectbox(
                        "Posición en el PDF",
                        list(range(1, len(pm_fotos) + 1)),
                        index=i,
                        key=f"pm_foto_pos_{i}_{getattr(arch, 'name', i)}",
                    ))
            pm_fotos_ordenadas = [
                arch for _, arch in sorted(zip(posiciones, pm_fotos), key=lambda t: t[0])
            ]

        st.divider()
        if st.button("📄 Generar PDF del formato", type="primary", use_container_width=True, key="pm_generar"):
            try:
                fotos_bytes = []
                fotos_fallidas = []
                with st.spinner("Procesando fotos y generando el PDF..."):
                    for arch in pm_fotos_ordenadas:
                        conv = foto_a_base64(arch)
                        if conv and conv.get("tipo") == "image/jpeg":
                            fotos_bytes.append(base64.b64decode(conv["datos"]))
                        else:
                            fotos_fallidas.append(getattr(arch, "name", "foto sin nombre"))
                if fotos_fallidas:
                    st.warning(
                        "⚠️ No se pudieron cargar estas fotos (formato no compatible): "
                        + ", ".join(fotos_fallidas)
                        + ". Intenta con fotos JPG o PNG."
                    )
                datos_pdf = {
                    "fecha": pm_fecha.strftime("%d/%m/%Y"),
                    "responsable": pm_responsable,
                    "planta": prueba_sel["planta"],
                    "periodicidad": pm_periodicidad,
                    "prueba": prueba_sel["prueba"],
                    "codigo": prueba_sel["codigo"],
                    "clave": prueba_sel["clave"],
                    "cantidad": prueba_sel["muestras"],
                    "caracteristica": prueba_sel["caracteristica"],
                    "especificacion": prueba_sel["especificacion"],
                    "valores": valores_pm,
                    "resultado": pm_resultado,
                    "conforme": pm_conforme == "Conforme",
                    "observaciones": pm_observaciones.strip(),
                    "fotos": fotos_bytes,
                    "inspector_key": pm_inspector_key,
                }
                pdf_bytes = generar_pdf_prueba(datos_pdf)
                nombre_pdf = "FO-ACP-090_" + "".join(
                    c if c.isalnum() or c in "-_" else "_" for c in prueba_sel["clave"]
                ) + "_" + pm_fecha.strftime("%Y%m%d") + ".pdf"
                st.success("✅ Formato generado. Descárgalo con el botón:")
                st.download_button(
                    "⬇️ Descargar PDF FO-ACP-090 Rev. 1",
                    data=pdf_bytes,
                    file_name=nombre_pdf,
                    mime="application/pdf",
                    use_container_width=True,
                    key="pm_descargar",
                )
            except Exception as e:
                st.error(f"⚠️ No se pudo generar el PDF: {e}")
with tab_revision_lpt:
    st.header("🔎 Revisión de registros PVC")
    st.markdown(
        "**1.** Sube el PDF escaneado de registros.  \n"
        "**2.** Pica el botón **Detectar blancos**.  \n"
        "**3.** La app revisa **todas las páginas** y te lista los posibles "
        "espacios en blanco: página, frente/reverso, renglón y casilla.")
    lpt_foto = st.file_uploader(
        "PDF de registros escaneados",
        type=["pdf"], key="lpt_foto")
    if lpt_foto:
        st.success(
            f"✔ Archivo cargado: {lpt_foto.name} "
            f"({lpt_foto.size / 1024 / 1024:.1f} MB)")
        lpt_sensibilidad = st.selectbox(
            "Qué tan estricta la revisión",
            ["Solo errores claros (recomendado)", "Revisión completa"],
            key="lpt_sensibilidad")
        _umbral_blanco = (0.0015 if "claros" in lpt_sensibilidad
                          else 0.004)

        st.markdown("**Prueba primero con una sola hoja** para ver si la "
                    "cuadrícula cae bien sobre la tabla:")
        _col_pag, _col_lado = st.columns(2)
        with _col_pag:
            lpt_pagina = st.number_input(
                "Página del PDF a probar", min_value=1, value=1, step=1,
                key="lpt_pagina")
        with _col_lado:
            lpt_lado = st.selectbox(
                "Esa página es", ["Frente", "Reverso"], key="lpt_lado")
        if st.button("👀 VER CUADRÍCULA EN ESTA PÁGINA",
                     key="lpt_cuadricula", use_container_width=True):
            try:
                import fitz as _fitz_una
                import numpy as _np_una
                from PIL import Image as _Img_una, ImageDraw as _Draw_una
                _doc_una = _fitz_una.open(stream=lpt_foto.getvalue(),
                                          filetype="pdf")
                _p_una = min(int(lpt_pagina), len(_doc_una)) - 1
                _pix_una = _doc_una[_p_una].get_pixmap(
                    dpi=120, colorspace=_fitz_una.csGRAY)
                _img_una = _np_una.frombuffer(
                    _pix_una.samples, dtype=_np_una.uint8).reshape(
                        _pix_una.height, _pix_una.width)
                _alto_u, _ancho_u = _img_una.shape
                _frente_u = (lpt_lado == "Frente")
                _xs_u = [x / 2200 * _ancho_u for x in
                         ([67, 140, 193, 246, 312, 402, 451, 495, 544, 748,
                           952, 1156, 1361, 1566, 1769, 1975] if _frente_u
                          else [60, 270, 481, 692, 903, 1115, 1326, 1535,
                                1623, 1975])]
                _nombres_u = (["Inspector", "Fecha", "Hora", "Código",
                               "Clave", "LPP", "IP", "IPT", "Ensamble boca",
                               "Ensamble espiga", "Muestra", "Aplastamiento",
                               "Diámetro externo", "Ovalidad máxima",
                               "Espesor de pared"] if _frente_u else
                              ["Longitud bocina", "Longitud", "Color",
                               "Apariencia del tubo", "Marcado del tubo",
                               "Apariencia del marcado", "Código de barras",
                               "Resultado (C/NC)", "Observaciones"])
                _req_u = ([0, 1, 2, 3, 4, 8, 9, 12, 13, 14] if _frente_u
                          else [1, 2, 3, 4, 5, 6, 7])
                _dark_u = (_img_una < 170).mean(axis=1)
                _runs_u = []
                _ini_u = None
                for _i_u, _v_u in enumerate(_dark_u > 0.4):
                    if _v_u and _ini_u is None:
                        _ini_u = _i_u
                    if not _v_u and _ini_u is not None:
                        _runs_u.append((_ini_u, _i_u - 1))
                        _ini_u = None
                _hdr_u = max(_runs_u, key=lambda _r: _r[1] - _r[0])
                _y0_u = _hdr_u[1] + 1
                _combinada_u = _y0_u > 0.45 * _alto_u
                if _combinada_u:
                    _nombres_u = ["Inspector", "Fecha/Hora", "Código",
                                  "Clave", "Tipo inspección",
                                  "Ensamble boca", "Ensamble espiga",
                                  "Gas atrapado", "Aplastamiento",
                                  "Diámetro externo", "Ovalidad máxima",
                                  "Espesor de pared", "Longitud bocina",
                                  "Longitud", "Color", "Apariencia del tubo",
                                  "Marcado del tubo",
                                  "Apariencia del marcado",
                                  "Código de barras", "Resultado (C/NC)",
                                  "Observaciones"]
                    _xs_u = [x / 1320 * _ancho_u for x in
                             [35, 90, 133, 198, 262, 295, 338, 381, 413,
                              446, 596, 675, 747, 822, 919, 963, 1006,
                              1049, 1093, 1136, 1171, 1238]]
                    _req_u = [0, 1, 2, 3, 5, 6, 9, 10, 11, 13, 14, 15, 16,
                              17, 18, 19]
                    _rh_u = 31.4 / 1020 * _alto_u
                    _frente_u = True
                else:
                    _rh_u = 37 / 1700 * _alto_u
                # Cuadrícula automática siguiendo las líneas de la hoja:
                # filas paralelas desde la primera línea bajo el encabezado
                # y columnas en las líneas verticales detectadas.
                _rowp_u = (_img_una < 170).mean(axis=1)
                _hpicos_u = []
                for _i_u in range(int(_y0_u) + 5, _alto_u - 5):
                    if (_rowp_u[_i_u] > 0.25
                            and _rowp_u[_i_u] >= _rowp_u[_i_u - 1]
                            and _rowp_u[_i_u] >= _rowp_u[_i_u + 1]):
                        if not _hpicos_u or _i_u - _hpicos_u[-1] > 8:
                            _hpicos_u.append(_i_u)
                _esp_u = [b - a for a, b in zip(_hpicos_u, _hpicos_u[1:])
                          if 12 < b - a < 60]
                if _esp_u:
                    _esp_u.sort()
                    _rh_u = float(_esp_u[len(_esp_u) // 2])
                _colp_u = (_img_una[int(_y0_u):int(_y0_u + 320)] < 170
                           ).mean(axis=0)
                _vlineas_u = []
                for _i_u in range(5, _ancho_u - 5):
                    if (_colp_u[_i_u] > 0.3
                            and _colp_u[_i_u] >= _colp_u[_i_u - 1]
                            and _colp_u[_i_u] >= _colp_u[_i_u + 1]):
                        if not _vlineas_u or _i_u - _vlineas_u[-1] > 12:
                            _vlineas_u.append(_i_u)
                if False and len(_vlineas_u) >= 6:
                    _xs_u = [float(_x) for _x in _vlineas_u]
                    _nombres_u = [f"Columna {_k + 1}"
                                  for _k in range(len(_xs_u) - 1)]
                    _req_u = list(range(len(_nombres_u)))
                    _combinada_u = False
                # El rayado horizontal largo cancela el renglón: esos
                # renglones se excluyen, no se revisan.
                _fila_dark_u = (_img_una < 190).mean(axis=1)
                _abajo_u = [r for r in _runs_u if r[0] > _y0_u + 100 and r[1] - r[0] > 15]
                _limite_u = (_abajo_u[0][0] - _rh_u if _abajo_u
                             else _alto_u)
                if _combinada_u and _abajo_u:
                    _rh_u = (_limite_u - _y0_u) / 10
                    _filas_u = 10
                else:
                    _filas_u = max(1, int((_limite_u - _y0_u) // _rh_u))
                _foto_u = _Img_una.fromarray(_img_una).convert("RGB")
                _dib_u = _Draw_una.Draw(_foto_u)
                _usados_u = 0
                _blancos_u = []
                _huecos_u = 0
                for _r_u in range(_filas_u):
                    _vals_u = []
                    for _j_u in range(len(_nombres_u)):
                        _cel_u = _img_una[
                            int(_y0_u + _r_u * _rh_u + 3):
                            int(_y0_u + (_r_u + 1) * _rh_u - 3),
                            int(_xs_u[_j_u] + 3):int(_xs_u[_j_u + 1] - 3)]
                        if _cel_u.size:
                            _sub_u = [float((b < 190).mean())
                                      for b in _np_una.array_split(
                                          _cel_u, 3, axis=0)
                                      for b in _np_una.array_split(b, 3, axis=1)
                                      if b.size]
                            _vals_u.append(max(_sub_u) if _sub_u else 0.0)
                        else:
                            _vals_u.append(0.0)
                    if _nombres_u and _nombres_u[0].startswith("Columna"):
                        _usado_u = _vals_u[0] > 0.04
                    elif _combinada_u:
                        _usado_u = (_vals_u[0] > 0.05 and _vals_u[2] > 0.05
                                    and _vals_u[3] > 0.05)
                    elif _frente_u:
                        _usado_u = (_vals_u[0] > 0.08 and _vals_u[1] > 0.04
                                    and _vals_u[2] > 0.05
                                    and _vals_u[3] > 0.09
                                    and _vals_u[4] > 0.08)
                    else:
                        _usado_u = _vals_u[2] > 0.025 or _vals_u[7] > 0.01
                    if not _usado_u:
                        _huecos_u += 1
                        if _huecos_u >= 3 and _usados_u:
                            break
                        continue
                    _huecos_u = 0
                    _usados_u += 1
                    for _j_u in _req_u:
                        _celda_u = _img_una[
                            int(_y0_u + _r_u * _rh_u + 3):
                            int(_y0_u + (_r_u + 1) * _rh_u - 3),
                            int(_xs_u[_j_u] + 3):int(_xs_u[_j_u + 1] - 3)]
                        _raya_u = bool(_celda_u.size and
                                       (_celda_u < 190).mean(axis=1).max()
                                       > 0.7)
                        _blanco_u = (_vals_u[_j_u] < _umbral_blanco
                                     and not _raya_u)
                        if _blanco_u:
                            _blancos_u.append(
                                f"Renglón {_r_u + 1}: {_nombres_u[_j_u]}")
                        _dib_u.rectangle(
                            [_xs_u[_j_u], _y0_u + _r_u * _rh_u,
                             _xs_u[_j_u + 1], _y0_u + (_r_u + 1) * _rh_u],
                            outline="red" if _blanco_u else "lime",
                            width=3)
                st.markdown(
                    f"**Página {_p_una + 1} ({lpt_lado}): "
                    f"{_usados_u} renglón(es) usado(s), "
                    f"{len(_blancos_u)} posible(s) blanco(s).** "
                    "Verde = casilla con tinta, rojo = posible blanco.")
                if _blancos_u:
                    st.write(" · ".join(_blancos_u))
                st.image(_foto_u, use_container_width=True)
                st.caption(
                    "Si los cuadros no caen sobre las casillas de la hoja, "
                    "mándame captura de esta imagen y ajusto la cuadrícula.")
                # Etiquetado para entrenar: recortes numerados de casillas
                _recortes_u = []
                _n_u = 0
                for _r_u in range(_filas_u):
                    for _j_u in _req_u:
                        _n_u += 1
                        _crop_u = _Img_una.fromarray(_img_una).convert(
                            "RGB").crop((
                            int(_xs_u[_j_u]), int(_y0_u + _r_u * _rh_u),
                            int(_xs_u[_j_u + 1]),
                            int(_y0_u + (_r_u + 1) * _rh_u)))
                        _recortes_u.append((_n_u, _r_u + 1, _nombres_u[_j_u],
                                            _crop_u))
                st.session_state["lpt_recortes"] = _recortes_u
                _cols_u = 6
                _cw_u = 220
                _ch_u = 90
                _filas_img_u = (len(_recortes_u) + _cols_u - 1) // _cols_u
                _hoja_u = _Img_una.new(
                    "RGB", (_cols_u * _cw_u, _filas_img_u * _ch_u), "white")
                _dib2_u = _Draw_una.Draw(_hoja_u)
                for _k_u, (_num_u, _ren_u, _nom_u, _crop_u) in enumerate(
                        _recortes_u):
                    _x_u = (_k_u % _cols_u) * _cw_u
                    _y_u = (_k_u // _cols_u) * _ch_u
                    _mini_u = _crop_u.copy()
                    _mini_u.thumbnail((_cw_u - 4, _ch_u - 22))
                    _hoja_u.paste(_mini_u, (_x_u + 2, _y_u + 20))
                    _dib2_u.text((_x_u + 4, _y_u + 3),
                                 f"{_num_u} R{_ren_u} {_nom_u}",
                                 fill="red")
                    _dib2_u.rectangle([_x_u, _y_u, _x_u + _cw_u - 1,
                                       _y_u + _ch_u - 1], outline="gray")
                st.markdown("**Etiquetado para entrenar la red:** cada "
                            "casilla tiene número. Escribe los números de "
                            "las que están **en blanco** y los de las "
                            "**canceladas/rayadas**. Las demás se toman "
                            "como llenas.")
                st.image(_hoja_u, use_container_width=True)
                _blancos_txt_u = st.text_input(
                    "Números en blanco (ej. 3, 15, 22)",
                    key="lpt_etq_blancos")
                _cancel_txt_u = st.text_input(
                    "Números cancelados/rayados (ej. 7, 8)",
                    key="lpt_etq_canceladas")
                if st.button("⬇️ PREPARAR DATASET ETIQUETADO",
                             key="lpt_dataset", use_container_width=True):
                    import io as _io_u
                    import zipfile as _zip_u
                    def _nums_u(_t):
                        return {int(x) for x in _t.replace(";", ",").split(",")
                                if x.strip().isdigit()}
                    _set_b_u = _nums_u(_blancos_txt_u)
                    _set_c_u = _nums_u(_cancel_txt_u)
                    _buf_u = _io_u.BytesIO()
                    with _zip_u.ZipFile(_buf_u, "w") as _zf_u:
                        _lineas_u = ["numero,renglon,casilla,etiqueta"]
                        for _num_u, _ren_u, _nom_u, _crop_u in _recortes_u:
                            _etq_u = ("blanco" if _num_u in _set_b_u else
                                      "cancelada" if _num_u in _set_c_u
                                      else "llena")
                            _b_u = _io_u.BytesIO()
                            _crop_u.save(_b_u, format="PNG")
                            _zf_u.writestr(
                                f"{_etq_u}/{_num_u:03d}_r{_ren_u}.png",
                                _b_u.getvalue())
                            _lineas_u.append(
                                f"{_num_u},{_ren_u},{_nom_u},{_etq_u}")
                        _zf_u.writestr("etiquetas.csv",
                                       "\n".join(_lineas_u))
                    st.download_button(
                        "⬇️ Descargar dataset (zip)",
                        data=_buf_u.getvalue(),
                        file_name="dataset_casillas.zip",
                        mime="application/zip", key="lpt_dataset_dl",
                        use_container_width=True)
                    st.success(
                        f"Dataset listo: {len(_set_b_u)} en blanco, "
                        f"{len(_set_c_u)} canceladas, "
                        f"{len(_recortes_u) - len(_set_b_u) - len(_set_c_u)} "
                        "llenas. Descárgalo y mándamelo por el chat.")
            except Exception as _e_una:
                st.error(f"No se pudo revisar esa página: {_e_una}")
        if st.button("🔎 DETECTAR BLANCOS EN TODO EL PDF",
                     key="lpt_detectar", type="primary",
                     use_container_width=True):
            try:
                import fitz as _fitz_det
                import numpy as _np_det
                _doc_det = _fitz_det.open(stream=lpt_foto.getvalue(),
                                          filetype="pdf")
                _frente_x = [67, 140, 193, 246, 312, 402, 451, 495, 544,
                             748, 952, 1156, 1361, 1566, 1769, 1975]
                _frente_n = ["Inspector", "Fecha", "Hora", "Código", "Clave",
                             "LPP", "IP", "IPT", "Ensamble boca",
                             "Ensamble espiga", "Muestra", "Aplastamiento",
                             "Diámetro externo", "Ovalidad máxima",
                             "Espesor de pared"]
                _reverso_x = [60, 270, 481, 692, 903, 1115, 1326, 1535,
                              1623, 1975]
                _reverso_n = ["Longitud bocina", "Longitud", "Color",
                              "Apariencia del tubo", "Marcado del tubo",
                              "Apariencia del marcado", "Código de barras",
                              "Resultado (C/NC)", "Observaciones"]
                _hallazgos_auto = []
                _resumen_hojas = []
                _renglones_frente = set()
                _progreso = st.progress(0, text="Revisando páginas…")
                for _p in range(len(_doc_det)):
                    _pix_det = _doc_det[_p].get_pixmap(
                        dpi=120, colorspace=_fitz_det.csGRAY)
                    _img = _np_det.frombuffer(
                        _pix_det.samples, dtype=_np_det.uint8).reshape(
                            _pix_det.height, _pix_det.width)
                    _alto, _ancho = _img.shape
                    _es_frente = (_p % 2 == 0)
                    _xs = [x / 2200 * _ancho for x in
                           (_frente_x if _es_frente else _reverso_x)]
                    _nombres = _frente_n if _es_frente else _reverso_n
                    _dark = (_img < 170).mean(axis=1)
                    _runs = []
                    _ini = None
                    for _i2, _v2 in enumerate(_dark > 0.4):
                        if _v2 and _ini is None:
                            _ini = _i2
                        if not _v2 and _ini is not None:
                            _runs.append((_ini, _i2 - 1))
                            _ini = None
                    _combinada = False
                    if _runs:
                        _hdr = max(_runs, key=lambda _rr: _rr[1] - _rr[0])
                        _y0 = _hdr[1] + 1
                        _combinada = _y0 > 0.45 * _alto
                    else:
                        _y0 = (590 if _es_frente else 650) / 1700 * _alto
                    _rh = 37 / 1700 * _alto
                    if _combinada:
                        _nombres = ["Inspector", "Fecha/Hora", "Código",
                                    "Clave", "Tipo inspección",
                                    "Ensamble boca", "Ensamble espiga",
                                    "Gas atrapado", "Aplastamiento",
                                    "Diámetro externo", "Ovalidad máxima",
                                    "Espesor de pared", "Longitud bocina",
                                    "Longitud", "Color",
                                    "Apariencia del tubo", "Marcado del tubo",
                                    "Apariencia del marcado",
                                    "Código de barras", "Resultado (C/NC)",
                                    "Observaciones"]
                        _xs = [x / 1320 * _ancho for x in
                               [35, 92, 137, 204, 271, 305, 350, 395, 428,
                                462, 618, 700, 775, 853, 954, 999, 1044,
                                1089, 1134, 1179, 1215, 1285]]
                        _rh = 31.4 / 1020 * _alto
                        _es_frente = True
                    _huecos = 0
                    _usados_hoja = []
                    _blancos_antes = len(_hallazgos_auto)
                    for _r in range(10 if _combinada else 20):
                        _vals = []
                        for _j in range(len(_nombres)):
                            _celda = _img[
                                int(_y0 + _r * _rh + 2):
                                int(_y0 + (_r + 1) * _rh - 2),
                                int(_xs[_j] + 2):int(_xs[_j + 1] - 2)]
                            _vals.append(
                                float((_celda < 170).mean())
                                if _celda.size else 0.0)
                        if _combinada:
                            _usado = (_vals[0] > 0.05 and _vals[2] > 0.05
                                      and _vals[3] > 0.05)
                        elif _es_frente:
                            # Solo cuentan renglones con nombre de
                            # inspector, fecha y hora.
                            # Inspector, fecha y hora, confirmados con
                            # código y clave: la diagonal de cancelación
                            # deja poca tinta en código/clave y no cuenta.
                            _usado = (_vals[0] > 0.08 and _vals[1] > 0.04
                                      and _vals[2] > 0.05
                                      and _vals[3] > 0.09
                                      and _vals[4] > 0.08)
                        else:
                            # El reverso usa los mismos renglones que su
                            # frente (página anterior del PDF).
                            _usado = _r in _renglones_frente
                        if not _usado:
                            # Los renglones usados van seguidos desde
                            # arriba: al primero sin inspector/fecha/hora
                            # se termina la hoja.
                            if _usados_hoja:
                                break
                            _huecos += 1
                            if _huecos >= 2:
                                break
                            continue
                        _huecos = 0
                        _usados_hoja.append(_r)
                        _requeridas = ([0, 1, 2, 3, 5, 6, 9, 10, 11, 13,
                                        14, 15, 16, 17, 18, 19]
                                       if _combinada else
                                       [0, 1, 2, 3, 4, 8, 9, 12, 13, 14]
                                       if _es_frente
                                       else [1, 2, 3, 4, 5, 6, 7])
                        for _j in _requeridas:
                            if _vals[_j] < _umbral_blanco:
                                _hallazgos_auto.append({
                                    "Página del PDF": _p + 1,
                                    "Renglón": _r + 1,
                                    "Casilla en blanco": _nombres[_j],
                                })
                        if _es_frente and not _combinada and max(_vals[5:8]) < _umbral_blanco:
                            _hallazgos_auto.append({
                                "Página del PDF": _p + 1,
                                "Renglón": _r + 1,
                                "Casilla en blanco": "Tipo de inspección",
                            })
                    if _es_frente:
                        _renglones_frente = set(_usados_hoja)
                    _resumen_hojas.append({
                        "Página del PDF": _p + 1,
                        "Renglones usados": len(_usados_hoja),
                        "Casillas en blanco": (
                            len(_hallazgos_auto) - _blancos_antes),
                    })
                    _progreso.progress(
                        (_p + 1) / len(_doc_det),
                        text=f"Revisando página {_p + 1} de {len(_doc_det)}")
                _progreso.empty()
                _df_resumen = pd.DataFrame(_resumen_hojas)
                st.markdown(
                    f"**Renglones usados por hoja** — total: "
                    f"{int(_df_resumen['Renglones usados'].sum())} "
                    f"renglones en {len(_df_resumen)} páginas")
                st.dataframe(_df_resumen, use_container_width=True,
                             hide_index=True)
                st.download_button(
                    "⬇️ Descargar conteo por hoja (CSV)",
                    data=_df_resumen.to_csv(index=False).encode("utf-8-sig"),
                    file_name="conteo_renglones_por_hoja.csv",
                    mime="text/csv", use_container_width=True,
                    key="lpt_conteo_csv")
                if _hallazgos_auto:
                    st.error(
                        f"⛔ Se encontraron {len(_hallazgos_auto)} posible(s) "
                        "casilla(s) en blanco. Revisa cada una en su página "
                        "antes de subir a archivo muerto.")
                    _df_auto = pd.DataFrame(_hallazgos_auto)
                    st.dataframe(_df_auto, use_container_width=True,
                                 hide_index=True)
                    st.download_button(
                        "⬇️ Descargar lista de blancos (CSV)",
                        data=_df_auto.to_csv(index=False).encode("utf-8-sig"),
                        file_name="blancos_registros.csv",
                        mime="text/csv", use_container_width=True,
                        key="lpt_auto_csv")
                    st.caption(
                        "La detección es por tinta en cada casilla: letra muy "
                        "clara u hoja chueca puede dar falsos avisos, por eso "
                        "se confirman a la vista.")
                else:
                    st.success(
                        "✅ No se detectaron casillas en blanco en el PDF.")
            except Exception as _e_det:
                st.error(f"No se pudo revisar el PDF: {_e_det}")
