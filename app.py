from flask import Flask, render_template, request, redirect, url_for, session, flash, send_file, send_from_directory, abort, jsonify
from werkzeug.security import generate_password_hash, check_password_hash
from werkzeug.utils import secure_filename
from functools import wraps
from contextlib import contextmanager
from pathlib import Path
from datetime import datetime
import sqlite3, os, uuid, csv, io, json, webbrowser, threading, zipfile, secrets, tempfile, shutil
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from math import isfinite
from tax_guide import TAX_GUIDE_ARTICLES, TAX_GUIDE_CATEGORIES

BASE = Path(__file__).resolve().parent

def configured_storage_path(variable, default_name, local_default):
    configured=os.environ.get(variable)
    if configured:
        path=Path(configured).expanduser()
        return path if path.is_absolute() else BASE/path
    if RENDER_DISK_PATH:
        return RENDER_DISK_PATH/default_name
    return local_default

render_disk_value=os.environ.get('RENDER_DISK_PATH','').strip()
RENDER_DISK_PATH=Path(render_disk_value).expanduser() if render_disk_value else None
if RENDER_DISK_PATH and not RENDER_DISK_PATH.is_absolute():
    RENDER_DISK_PATH=BASE/RENDER_DISK_PATH

DB = configured_storage_path('DATABASE_PATH','database.db',BASE/'database.db')
UPLOAD = configured_storage_path('UPLOAD_DIR','uploads',BASE/'instance'/'uploads')
REPORT_DIR = configured_storage_path('REPORTS_DIR','reports',BASE/'reports')
ALLOWED = {'pdf','png','jpg','jpeg','webp','xlsx','xls','csv','doc','docx'}
ANALYSIS_UPLOADS = {'pdf', 'jpg', 'jpeg', 'png', 'xlsx'}
ANNEX_SOURCE = 'https://www.sunat.gob.pe/legislacion/renta/regla/anexo.pdf'
ANNEX_VERSIONS = [
    {
        'year': 2026,
        'version': 'Anexo 1 – 2026',
        'description': 'Actualización del listado de países o territorios de baja o nula imposición.',
        'decree': 'D.S. N.º 234-2026-EF',
        'effective_from': '01/01/2026',
        'published': '26 de noviembre de 2026',
        'status': 'Vigente',
        'timeline': 'Actualiza el listado de jurisdicciones (44) y precisa su alcance.',
    },
    {
        'year': 2025,
        'version': 'Anexo 1 – 2025',
        'description': 'Modificación y actualización de jurisdicciones.',
        'decree': 'D.S. N.º 278-2024-EF',
        'effective_from': '01/01/2025',
        'published': '2025',
        'status': 'Histórica',
        'timeline': 'Incorpora y excluye jurisdicciones del Anexo 1.',
    },
    {
        'year': 2024,
        'version': 'Anexo 1 – 2024',
        'description': 'Actualización anual del listado.',
        'decree': 'D.S. N.º 289-2023-EF',
        'effective_from': '01/01/2024',
        'published': '2024',
        'status': 'Histórica',
        'timeline': 'Ajuste anual del directorio.',
    },
    {
        'year': 2023,
        'version': 'Anexo 1 – 2023',
        'description': 'Actualización y precisión de jurisdicciones.',
        'decree': 'D.S. N.º 412-2022-EF',
        'effective_from': '01/01/2023',
        'published': '2023',
        'status': 'Histórica',
        'timeline': 'Actualización y precisión de criterios.',
    },
]
ANNEX_JURISDICTIONS = [
    'Anguila', 'Antigua y Barbuda', 'Aruba', 'Bailía de Jersey', 'Barbados',
    'Belice', 'Bermudas', 'Curazao', 'Estado Independiente de Samoa',
    'Federación de San Cristóbal y Nieves', 'Gibraltar', 'Granada', 'Guam',
    'Guernsey', 'Isla de Man', 'Islas Caimán', 'Islas Cook', 'Islas Monserrat',
    'Islas Turcas y Caicos', 'Islas Vírgenes Británicas',
    'Islas Vírgenes de Estados Unidos de América', 'Labuán',
    'Mancomunidad de Dominica', 'Mancomunidad de las Bahamas', 'Niue',
    'Principado de Andorra', 'Principado de Liechtenstein',
    'Principado de Mónaco', 'Región Administrativa Especial de Hong Kong',
    'Reino de Bahréin', 'Reino de Tonga', 'República de Chipre',
    'República de las Islas Marshall', 'República de Liberia',
    'República de Maldivas', 'República de Nauru', 'República de Panamá',
    'República de Seychelles', 'República de Trinidad y Tobago',
    'República de Vanuatu', 'Sint Maarten', 'San Vicente y las Granadinas',
    'Samoa Americana', 'Santa Lucía',
]
JURISDICTION_COORDINATES = {
    'Anguila': (18.22, -63.05), 'Antigua y Barbuda': (17.06, -61.80),
    'Aruba': (12.52, -69.97), 'Bailía de Jersey': (49.20, -2.13),
    'Barbados': (13.19, -59.54), 'Belice': (17.19, -88.50),
    'Bermudas': (32.30, -64.75), 'Curazao': (12.17, -68.99),
    'Estado Independiente de Samoa': (-13.80, -172.10),
    'Federación de San Cristóbal y Nieves': (17.35, -62.78),
    'Gibraltar': (36.14, -5.35), 'Granada': (12.12, -61.68),
    'Guam': (13.44, 144.79), 'Guernsey': (49.45, -2.58),
    'Isla de Man': (54.23, -4.55), 'Islas Caimán': (19.31, -81.25),
    'Islas Cook': (-21.24, -159.78), 'Islas Monserrat': (16.74, -62.19),
    'Islas Turcas y Caicos': (21.69, -71.80),
    'Islas Vírgenes Británicas': (18.42, -64.64),
    'Islas Vírgenes de Estados Unidos de América': (18.34, -64.90),
    'Labuán': (5.28, 115.24), 'Mancomunidad de Dominica': (15.41, -61.37),
    'Mancomunidad de las Bahamas': (25.03, -77.40), 'Niue': (-19.05, -169.92),
    'Principado de Andorra': (42.51, 1.52),
    'Principado de Liechtenstein': (47.17, 9.56),
    'Principado de Mónaco': (43.74, 7.42),
    'Región Administrativa Especial de Hong Kong': (22.32, 114.17),
    'Reino de Bahréin': (26.07, 50.55), 'Reino de Tonga': (-21.18, -175.20),
    'República de Chipre': (35.13, 33.43),
    'República de las Islas Marshall': (7.09, 171.38),
    'República de Liberia': (6.43, -9.43),
    'República de Maldivas': (3.20, 73.22),
    'República de Nauru': (-0.52, 166.93),
    'República de Panamá': (8.98, -79.52),
    'República de Seychelles': (-4.68, 55.49),
    'República de Trinidad y Tobago': (10.69, -61.22),
    'República de Vanuatu': (-17.73, 168.32), 'Sint Maarten': (18.04, -63.05),
    'San Vicente y las Granadinas': (13.25, -61.20),
    'Samoa Americana': (-14.27, -170.70), 'Santa Lucía': (13.91, -60.98),
}
app = Flask(__name__)

def format_money(value):
    amount=Decimal(str(value)).quantize(MONEY_CENT,rounding=ROUND_HALF_UP)
    return f'{amount:,.2f}'

app.jinja_env.filters['money']=format_money

def load_secret_key():
    configured=os.environ.get('SECRET_KEY')
    if configured:
        return configured
    secret_root=RENDER_DISK_PATH if RENDER_DISK_PATH else BASE/'instance'
    secret_path=secret_root/'secret_key'
    secret_path.parent.mkdir(parents=True,exist_ok=True)
    try:
        with secret_path.open('x',encoding='utf-8') as secret_file:
            secret_file.write(secrets.token_hex(32))
    except FileExistsError:
        pass
    return secret_path.read_text(encoding='utf-8').strip()

app.secret_key = load_secret_key()
app.config['MAX_CONTENT_LENGTH'] = 20 * 1024 * 1024

MODULES = [
 ('Analizar operación','analizar-operacion','Registra y evalúa operaciones empresariales con una clasificación preliminar explicada.'),
 ('Intereses y EBITDA','intereses-ebitda','Calcula el límite orientativo de intereses y controla los arrastres por ejercicio.'),
 ('Jurisdicciones especiales','jurisdicciones','Consulta y actualiza la lista del Anexo 1 y documenta regímenes especiales.'),
]

MONEY_CENT = Decimal('0.01')
INTEREST_EXCEPTIONS = {
    'financial_entity': 'Empresa del sistema financiero, seguros o factoring elegible',
    'income_threshold': 'Ingresos netos del ejercicio no mayores a 2,500 UIT',
    'ppp_developer': 'Desarrollo de proyectos comprendidos en el marco de APP del D. Leg. 1224',
    'project_assets': 'Intereses de financiamiento de proyectos en activos',
    'qualified_bonds': 'Intereses de emisión de valores mobiliarios que cumple las condiciones legales',
    'unclassified': 'Otra excepción que requiere revisión normativa',
}

def parse_interest_amount(value):
    raw=str(value or '').strip().replace('\u00a0','').replace(' ','')
    if not raw:
        raise ValueError('Falta un importe.')
    if ',' in raw and '.' in raw:
        if raw.rfind(',') > raw.rfind('.'):
            raw=raw.replace('.','').replace(',','.')
        else:
            raw=raw.replace(',','')
    elif ',' in raw:
        raw=raw.replace(',','.')
    try:
        amount=Decimal(raw)
    except InvalidOperation as error:
        raise ValueError('Importe inválido.') from error
    if not amount.is_finite() or amount < 0:
        raise ValueError('Los importes deben ser valores finitos no negativos.')
    try:
        return amount.quantize(MONEY_CENT,rounding=ROUND_HALF_UP)
    except InvalidOperation as error:
        raise ValueError('El importe excede el rango que puede calcularse.') from error

def interest_amount_number(amount):
    return float(amount.quantize(MONEY_CENT,rounding=ROUND_HALF_UP))

def restore_interest_record(inputs,results,exercise_year):
    if 'prior_tax_base' in results:
        inputs=dict(inputs)
        results=dict(results)
        results.setdefault('excluded_exempt_interest_income',0.0)
        results.setdefault(
            'eligible_exempt_interest_income',
            max(results.get('current_exempt_interest_income',0.0)-results['excluded_exempt_interest_income'],0.0),
        )
        results.setdefault('qualified_bond_check',{
            'primary_offer':'desconocido','nominative':'desconocido',
            'unrelated_investors':0,'criteria_met':False,
        })
        return inputs,results
    inputs=dict(inputs)
    results=dict(results)
    prior_net_interest=max(
        Decimal(str(inputs.get('prior_interest_expense',0)))
        -Decimal(str(inputs.get('prior_interest_income',0))),
        Decimal('0'),
    )
    prior_tax_base=max(
        Decimal(str(inputs.get('prior_taxable_income',0)))
        -Decimal(str(inputs.get('prior_losses',0))),
        Decimal('0'),
    )
    carried_interest=Decimal(str(inputs.get('carried_interest',0)))
    carry_year=int(inputs.get('carry_year') or 0)
    carry_expiry=carry_year+4 if carry_year else None
    old_exception=bool(inputs.get('exception_confirmed'))
    legacy_lots=[]
    if carried_interest:
        legacy_lots.append({
            'source_year':carry_year or exercise_year,
            'expiry_year':carry_expiry or exercise_year,
            'amount':float(carried_interest),
            'used':float(results.get('allowed_carry',0)),
            'remaining':float(results.get('carry_remaining',0)),
        })
    inputs.setdefault('carry_lots',[
        {'source_year':carry_year,'amount':float(carried_interest)}
    ] if carried_interest and carry_year else [])
    results.setdefault('prior_tax_base',float(prior_tax_base))
    results.setdefault('prior_net_interest',float(prior_net_interest))
    results.setdefault('prior_interest_computable',float(prior_net_interest))
    results.setdefault('current_interest_expense',float(inputs.get('current_interest_expense',0)))
    results.setdefault('current_interest_income',float(inputs.get('current_interest_income',0)))
    results.setdefault('current_interest_raw',results['current_interest_expense']-results['current_interest_income'])
    results.setdefault('current_exempt_interest_income',0.0)
    results.setdefault('excluded_exempt_interest_income',0.0)
    results.setdefault('eligible_exempt_interest_income',0.0)
    results.setdefault('exempt_interest_offset',0.0)
    results.setdefault('allowed_before_exempt',results.get('allowed_current',0)+results.get('allowed_carry',0))
    results.setdefault('deductible_total',results.get('allowed_current',0)+results.get('allowed_carry',0))
    results.setdefault('excess_current_by_limit',results.get('excess_current',0))
    results.setdefault('carry_lots',legacy_lots)
    results.setdefault('exception_type','unclassified' if old_exception else 'none')
    results.setdefault('exception_label','Otra excepción que requiere revisión' if old_exception else 'Ninguna declarada')
    results.setdefault('exception_detail',inputs.get('exception_detail',''))
    results.setdefault(
        'exception_status',
        'Registro anterior al desglose actual; la excepción y la información complementaria no quedaron verificadas en el sistema.'
        if old_exception else 'Registro anterior al desglose actual; valida que no corresponda una excepción.',
    )
    results.setdefault('net_income_uit',None)
    results.setdefault('special_interest_amount',0.0)
    results.setdefault('qualified_bond_check',{
        'primary_offer':'desconocido','nominative':'desconocido',
        'unrelated_investors':0,'criteria_met':False,
    })
    results['status']=results.get('status','')+' Registro legado: la versión actual solicita información adicional; revisa los campos pendientes antes de reutilizar este resultado.'
    return inputs,results

def evaluate_interest_exception(exception_type,net_income_uit,bond_check=None):
    if exception_type=='none':
        return 'No se declaró una excepción; se muestra el cálculo ordinario como resultado preliminar.'
    if exception_type=='income_threshold':
        if net_income_uit is None:
            raise ValueError('Indica los ingresos netos del ejercicio expresados en UIT.')
        if net_income_uit<=Decimal('2500'):
            return 'Posible excepción por ingresos netos de hasta 2,500 UIT; valida el importe, la UIT aplicable y el sustento antes de concluir.'
        return 'El importe declarado supera 2,500 UIT; esta excepción no se aplica según los datos ingresados.'
    if exception_type=='qualified_bonds':
        if bond_check and bond_check['criteria_met']:
            return 'Las condiciones de oferta pública primaria nacional, valores nominativos y al menos cinco inversionistas no vinculados fueron declaradas como cumplidas; valida la documentación. Estos intereses se computan en el límite y pueden deducirse aun si lo exceden.'
        return 'Las respuestas no confirman todas las condiciones legales de la emisión; no se aplica la excepción y se mantiene el cálculo ordinario como referencia.'
    return f'{INTEREST_EXCEPTIONS[exception_type]}: posible excepción informada, pendiente de validar requisitos y evidencia; el límite ordinario se conserva solo como referencia.'

@contextmanager
def db():
    DB.parent.mkdir(parents=True,exist_ok=True)
    con=sqlite3.connect(DB)
    con.row_factory=sqlite3.Row
    con.execute('PRAGMA foreign_keys=ON')
    try:
        yield con
        con.commit()
    except Exception:
        con.rollback()
        raise
    finally:
        con.close()

def init_db():
    DB.parent.mkdir(parents=True,exist_ok=True)
    UPLOAD.mkdir(parents=True,exist_ok=True)
    REPORT_DIR.mkdir(parents=True,exist_ok=True)
    migrate_legacy_storage()
    with db() as c:
        c.executescript('''
        CREATE TABLE IF NOT EXISTS users(id INTEGER PRIMARY KEY, name TEXT NOT NULL, email TEXT UNIQUE NOT NULL, password TEXT NOT NULL, created_at TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS batches(id INTEGER PRIMARY KEY, batch_code TEXT NOT NULL, user_id INTEGER NOT NULL, filename TEXT NOT NULL, file_type TEXT NOT NULL, created_at TEXT NOT NULL, FOREIGN KEY(user_id) REFERENCES users(id) ON DELETE CASCADE);
        CREATE TABLE IF NOT EXISTS cases(id INTEGER PRIMARY KEY, code TEXT NOT NULL, user_id INTEGER NOT NULL, batch_id INTEGER, company TEXT NOT NULL, ruc TEXT, category TEXT NOT NULL, description TEXT, amount REAL DEFAULT 0, accepted REAL DEFAULT 0, repair REAL DEFAULT 0, status TEXT DEFAULT 'Pendiente', operation_date TEXT, created_at TEXT NOT NULL, FOREIGN KEY(user_id) REFERENCES users(id) ON DELETE CASCADE, FOREIGN KEY(batch_id) REFERENCES batches(id) ON DELETE SET NULL);
        CREATE TABLE IF NOT EXISTS attachments(id INTEGER PRIMARY KEY, user_id INTEGER NOT NULL, case_id INTEGER, batch_id INTEGER, filename TEXT NOT NULL, original_name TEXT NOT NULL, created_at TEXT NOT NULL, FOREIGN KEY(user_id) REFERENCES users(id) ON DELETE CASCADE, FOREIGN KEY(case_id) REFERENCES cases(id) ON DELETE CASCADE, FOREIGN KEY(batch_id) REFERENCES batches(id) ON DELETE CASCADE);
        CREATE TABLE IF NOT EXISTS reports(id INTEGER PRIMARY KEY, user_id INTEGER NOT NULL, case_id INTEGER, filename TEXT NOT NULL, created_at TEXT NOT NULL, FOREIGN KEY(user_id) REFERENCES users(id) ON DELETE CASCADE, FOREIGN KEY(case_id) REFERENCES cases(id) ON DELETE CASCADE);
        CREATE TABLE IF NOT EXISTS jurisdictions(id INTEGER PRIMARY KEY, name TEXT UNIQUE NOT NULL, official_name TEXT, jurisdiction_type TEXT NOT NULL DEFAULT 'País o territorio', is_annex1 INTEGER NOT NULL DEFAULT 1, legal_basis TEXT, effective_from TEXT, source TEXT, latitude REAL, longitude REAL, updated_at TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS jurisdiction_versions(id INTEGER PRIMARY KEY, jurisdiction_id INTEGER NOT NULL, name TEXT NOT NULL, official_name TEXT, jurisdiction_type TEXT NOT NULL, is_annex1 INTEGER NOT NULL, legal_basis TEXT, effective_from TEXT, source TEXT, latitude REAL, longitude REAL, changed_by INTEGER, created_at TEXT NOT NULL, FOREIGN KEY(jurisdiction_id) REFERENCES jurisdictions(id) ON DELETE CASCADE, FOREIGN KEY(changed_by) REFERENCES users(id) ON DELETE SET NULL);
        CREATE TABLE IF NOT EXISTS case_revisions(id INTEGER PRIMARY KEY, case_id INTEGER NOT NULL, user_id INTEGER NOT NULL, snapshot TEXT NOT NULL, created_at TEXT NOT NULL, FOREIGN KEY(case_id) REFERENCES cases(id) ON DELETE CASCADE, FOREIGN KEY(user_id) REFERENCES users(id) ON DELETE CASCADE);
        CREATE TABLE IF NOT EXISTS interest_calculations(id INTEGER PRIMARY KEY, user_id INTEGER NOT NULL, company TEXT NOT NULL, exercise_year INTEGER NOT NULL, inputs TEXT NOT NULL, results TEXT NOT NULL, created_at TEXT NOT NULL, FOREIGN KEY(user_id) REFERENCES users(id) ON DELETE CASCADE);
        CREATE TABLE IF NOT EXISTS regime_assessments(id INTEGER PRIMARY KEY, user_id INTEGER NOT NULL, regime_name TEXT NOT NULL, jurisdiction TEXT, answers TEXT NOT NULL, result TEXT NOT NULL, created_at TEXT NOT NULL, FOREIGN KEY(user_id) REFERENCES users(id) ON DELETE CASCADE);
        CREATE TABLE IF NOT EXISTS tax_effect_calculations(id INTEGER PRIMARY KEY, user_id INTEGER NOT NULL, company TEXT NOT NULL, exercise_year INTEGER NOT NULL, inputs TEXT NOT NULL, results TEXT NOT NULL, created_at TEXT NOT NULL, FOREIGN KEY(user_id) REFERENCES users(id) ON DELETE CASCADE);
        ''')
        report_cols={r['name'] for r in c.execute('PRAGMA table_info(reports)').fetchall()}
        for col, col_type in [
            ('report_code','TEXT'),('company','TEXT'),('operation_type','TEXT'),
            ('exercise_year','INTEGER'),('report_type','TEXT'),
            ('cases_count','INTEGER NOT NULL DEFAULT 0'),
        ]:
            if col not in report_cols:
                c.execute(f'ALTER TABLE reports ADD COLUMN {col} {col_type}')
        # Migraciones compatibles con bases de datos de versiones anteriores.
        cols={r['name'] for r in c.execute('PRAGMA table_info(cases)').fetchall()}
        if 'classification_reason' not in cols:
            c.execute('ALTER TABLE cases ADD COLUMN classification_reason TEXT')
        if 'igv_note' not in cols:
            c.execute('ALTER TABLE cases ADD COLUMN igv_note TEXT')
        for col in ['operation_type','business_related','has_receipt','payment_method',
                    'tax_year','currency','supplier_name','supplier_country',
                    'supplier_address','supplier_type','related_party',
                    'intermediary','preferential_regime','regime_known',
                    'review_amount','rule_refs']:
            if col not in cols:
                col_type = 'REAL DEFAULT 0' if col == 'review_amount' else (
                    'INTEGER' if col == 'tax_year' else 'TEXT'
                )
                c.execute(f'ALTER TABLE cases ADD COLUMN {col} {col_type}')
        c.execute('''UPDATE cases SET status='Analizado'
            WHERE status='En revisión'
              AND business_related='si'
              AND has_receipt='si'
              AND COALESCE(TRIM(description),'')<>''
              AND related_party='no'
              AND COALESCE(preferential_regime,'')<>'si'
              AND category LIKE 'Potencialmente deducible%'
              AND COALESCE(review_amount,0)=0
              AND COALESCE(rule_refs,'')=''
              AND COALESCE(repair,0)<=0''')
        jurisdiction_cols={r['name'] for r in c.execute('PRAGMA table_info(jurisdictions)').fetchall()}
        if 'latitude' not in jurisdiction_cols:
            c.execute('ALTER TABLE jurisdictions ADD COLUMN latitude REAL')
        if 'longitude' not in jurisdiction_cols:
            c.execute('ALTER TABLE jurisdictions ADD COLUMN longitude REAL')
        if not c.execute('SELECT 1 FROM jurisdictions LIMIT 1').fetchone():
            now = datetime.now().isoformat(timespec='seconds')
            c.executemany(
                'INSERT INTO jurisdictions(name,official_name,jurisdiction_type,is_annex1,legal_basis,effective_from,source,latitude,longitude,updated_at) VALUES(?,?,?,?,?,?,?,?,?,?)',
                [(name, name, 'País o territorio', 1,
                  'Anexo 1 del Reglamento de la Ley del Impuesto a la Renta',
                  '', ANNEX_SOURCE, *JURISDICTION_COORDINATES.get(name,(None,None)),now) for name in ANNEX_JURISDICTIONS]
            )
        if not c.execute('SELECT 1 FROM jurisdiction_versions LIMIT 1').fetchone():
            c.execute('INSERT INTO jurisdiction_versions(jurisdiction_id,name,official_name,jurisdiction_type,is_annex1,legal_basis,effective_from,source,latitude,longitude,created_at) SELECT id,name,official_name,jurisdiction_type,is_annex1,legal_basis,effective_from,source,latitude,longitude,updated_at FROM jurisdictions')
def migrate_legacy_storage():
    legacy_database=BASE/'database.db'
    if DB.resolve()!=legacy_database.resolve() and not DB.exists() and legacy_database.is_file():
        source=sqlite3.connect(legacy_database)
        destination=sqlite3.connect(DB)
        try:
            source.backup(destination)
        finally:
            destination.close()
            source.close()

    legacy_directories=[
        (BASE/'instance'/'uploads',UPLOAD),
        (BASE/'static'/'uploads',UPLOAD),
        (BASE/'reports',REPORT_DIR),
    ]
    for source_dir,target_dir in legacy_directories:
        if not source_dir.is_dir() or source_dir.resolve()==target_dir.resolve():
            continue
        for item in source_dir.rglob('*'):
            if not item.is_file() or item.is_symlink():
                continue
            target=target_dir/item.relative_to(source_dir)
            if target.exists():
                continue
            target.parent.mkdir(parents=True,exist_ok=True)
            shutil.copy2(item,target)

def classify_operation(description, business_related, has_receipt, operation_type, payment_method):
    """Filtro académico preliminar; no sustituye la revisión legal del caso."""
    text=(description or '').lower()
    kind=(operation_type or '').lower()
    combined=text+' '+kind
    if business_related == 'no' or any(k in combined for k in ['gasto personal','uso personal','compra familiar','multa','sancion','sanción','interes moratorio tributario']):
        return ('Posible gasto no deducible','La descripción o la respuesta indica un uso ajeno al negocio o un concepto que requiere revisar las prohibiciones legales. Verifica el supuesto y su sustento normativo antes de confirmar el reparo.','No se debe utilizar crédito fiscal sin verificar causalidad, comprobante y los requisitos de la Ley del IGV.')
    if any(k in (text+' '+kind) for k in ['representacion','representación','recreativo','vehiculo','vehículo','viaje','viatico','viático','interes','interés','remuneracion','remuneración','donacion','donación','gastos de movilidad']):
        return ('Gasto sujeto a límite o regla específica','La naturaleza de la operación puede estar sometida a límites cuantitativos, condiciones o reglas especiales. El sistema no aplica porcentajes automáticos: debe completarse el análisis del ejercicio y la norma aplicable.','El crédito fiscal se evalúa separadamente conforme a los requisitos del IGV; no se presume por la clasificación en renta.')
    if business_related != 'si':
        return ('Revisión necesaria','No se confirmó la relación con la actividad empresarial. Se requiere información adicional para evaluar causalidad, normalidad y razonabilidad.','Crédito fiscal pendiente de verificar causalidad y requisitos formales y sustanciales.')
    if has_receipt != 'si':
        return ('Gasto condicionado / requiere sustento','No se indicó comprobante válido o documentación suficiente. La deducción y el crédito fiscal dependen del documento, la operación real y los demás requisitos aplicables.','Crédito fiscal pendiente de verificación documental y de los requisitos de la Ley del IGV.')
    if business_related != 'si':
        return ('Revisión necesaria','Falta confirmar la relación con la generación de renta o el mantenimiento de la fuente. No corresponde concluir automáticamente la deducibilidad.','Crédito fiscal pendiente de verificar causalidad y requisitos formales y sustanciales.')
    return ('Potencialmente deducible – verificar requisitos','La información inicial no revela una alerta evidente, pero deben revisarse causalidad, razonabilidad, devengo, comprobante, medio de pago y reglas específicas del gasto.','Evaluar por separado los requisitos del crédito fiscal del IGV. No se otorga automáticamente.')

def analyze_tax_operation(data, amount, annex_jurisdiction=False):
    """Provide a cautious academic screening; jurisdiction alone never decides deductibility."""
    category, reason, igv_note = classify_operation(
        data.get('description'), data.get('business_related'),
        data.get('has_receipt'), data.get('operation_type'),
        data.get('payment_method')
    )
    notices = []
    refs = []
    operation = (data.get('operation_type') or '').strip().lower()
    if data.get('supplier_country'):
        if annex_jurisdiction:
            notices.append(
                'El proveedor figura en la versión cargada del Anexo 1. Esto activa revisión del artículo 44, inciso m), pero no determina por sí solo que el gasto sea no deducible: deben verificarse la naturaleza de la operación, las excepciones y la norma vigente del ejercicio.'
            )
            refs.append('LIR, art. 44, inc. m); Reglamento, Anexo 1')
            exceptions=('préstamo','prestamo','crédito','credito','seguro','reaseguro',
                        'nave','aeronave','transporte internacional','canal de panamá')
            if any(term in operation for term in exceptions):
                notices.append(
                    'La naturaleza declarada podría corresponder a una excepción legal relacionada con crédito, seguros o reaseguros, naves o aeronaves, transporte internacional o derecho de pase por el canal de Panamá. Verifica las condiciones legales; la excepción no se presume.'
                )
        elif not (
            data.get('preferential_regime')=='no'
            and data.get('regime_known')=='si'
        ):
            notices.append(
                'La jurisdicción no figura en la lista cargada del Anexo 1. Esto no descarta que exista un régimen fiscal preferencial ni sustituye la verificación de la versión aplicable al ejercicio.'
            )
        if data.get('preferential_regime') == 'si':
            notices.append(
                'Se indicó un régimen fiscal especial. Debe evaluarse con los criterios del Reglamento y la información del régimen; los incentivos fiscales de un país no bastan, por sí solos, para concluir que califica.'
            )
            refs.append('Reglamento, arts. 86 y 87')
        elif data.get('preferential_regime') != 'no':
            notices.append('No se confirmó si el proveedor está acogido a un régimen fiscal especial; ese punto queda pendiente.')
    if data.get('related_party') == 'si':
        notices.append('La vinculación declarada exige revisar valor de mercado y obligaciones de precios de transferencia según el caso.')
        refs.append('LIR, arts. 32 y 32-A')
    if 'interés' in operation or 'interes' in operation or 'préstamo' in operation or 'prestamo' in operation:
        notices.append('Para intereses debe completarse el análisis específico del artículo 37, inciso a), incluidas las excepciones antes de aplicar el límite de EBITDA.')
        refs.append('LIR, art. 37, inc. a); Reglamento, art. 21')
    if (data.get('business_related') != 'si' or data.get('has_receipt') != 'si'
            or notices or 'límite' in category.lower() or 'limite' in category.lower()
            or 'condicionad' in category.lower()):
        review_amount = amount
    else:
        review_amount = 0
    if notices:
        reason = reason + ' ' + ' '.join(notices)
        if category.startswith('Potencialmente deducible'):
            category = 'Pendiente de revisión especializada'
    if data.get('related_party') == 'si' and category.startswith('Potencialmente deducible'):
        category = 'Condicionado a revisión de precios de transferencia'
    return category, reason, igv_note, review_amount, '; '.join(refs)

def determine_case_status(data, category, review_amount, rule_refs):
    """Mark complete, unflagged screenings as analyzed without implying legal approval."""
    if (
        data.get('business_related')=='si'
        and data.get('has_receipt')=='si'
        and bool((data.get('description') or '').strip())
        and data.get('related_party')=='no'
        and data.get('preferential_regime')!='si'
        and (category or '').startswith('Potencialmente deducible')
        and not review_amount
        and not rule_refs
    ):
        return 'Analizado'
    return 'En revisión'

def valid_analysis_document(upload):
    if not upload or not upload.filename:
        return True
    extension=upload.filename.rsplit('.',1)[-1].lower() if '.' in upload.filename else ''
    if extension not in ANALYSIS_UPLOADS:
        return False
    signature=upload.stream.read(8)
    upload.stream.seek(0)
    if extension=='pdf':
        return signature.startswith(b'%PDF-')
    if extension in {'jpg','jpeg'}:
        return signature.startswith(b'\xff\xd8\xff')
    if extension=='png':
        return signature.startswith(b'\x89PNG\r\n\x1a\n')
    if extension=='xlsx':
        try:
            with zipfile.ZipFile(upload.stream) as workbook:
                valid='xl/workbook.xml' in workbook.namelist()
        except zipfile.BadZipFile:
            valid=False
        finally:
            upload.stream.seek(0)
        return valid
    return False

def login_required(f):
    @wraps(f)
    def w(*a,**k):
        if not session.get('user_id'): return redirect(url_for('login'))
        return f(*a,**k)
    return w

def current_user():
    with db() as c: return c.execute('SELECT id,name,email,created_at FROM users WHERE id=?',(session['user_id'],)).fetchone()

def owned_case(case_id):
    with db() as c: return c.execute('SELECT * FROM cases WHERE id=? AND user_id=?',(case_id,session['user_id'])).fetchone()

@app.context_processor
def inject():
    user=current_user() if session.get('user_id') else None
    notifications=0
    if user:
        with db() as c:
            row=c.execute('SELECT COUNT(*) total FROM cases WHERE user_id=? AND status<>"Analizado" AND (category LIKE "%revisión%" OR category LIKE "%revision%" OR category LIKE "%pendiente%" OR category LIKE "%condicionad%")',(session['user_id'],)).fetchone()
            notifications=row['total']
    return {'user':user,'modules':MODULES,'current_year':datetime.now().year,'notification_count':notifications}

@app.route('/')
def index(): return redirect(url_for('dashboard') if session.get('user_id') else url_for('login'))

@app.route('/register',methods=['GET','POST'])
def register():
    if request.method=='POST':
        name=request.form.get('name','').strip(); email=request.form.get('email','').strip().lower(); pw=request.form.get('password',''); confirm=request.form.get('confirm','')
        if not name or not email or len(pw)<6 or pw!=confirm: flash('Verifica los datos y asegúrate de que las contraseñas coincidan (mínimo 6 caracteres).','error')
        else:
            try:
                with db() as c: c.execute('INSERT INTO users(name,email,password,created_at) VALUES(?,?,?,?)',(name,email,generate_password_hash(pw),datetime.now().isoformat(timespec='seconds')))
                flash('Cuenta creada. Ya puedes iniciar sesión.','success'); return redirect(url_for('login'))
            except sqlite3.IntegrityError: flash('Ese correo ya está registrado.','error')
    return render_template('auth.html',mode='register')

@app.route('/login',methods=['GET','POST'])
def login():
    if request.method=='POST':
        with db() as c: u=c.execute('SELECT * FROM users WHERE email=?',(request.form.get('email','').strip().lower(),)).fetchone()
        if u and check_password_hash(u['password'],request.form.get('password','')): session.clear(); session['user_id']=u['id']; return redirect(url_for('dashboard'))
        flash('Correo o contraseña incorrectos.','error')
    return render_template('auth.html',mode='login')

@app.route('/logout')
def logout(): session.clear(); return redirect(url_for('login'))

@app.route('/dashboard')
@login_required
def dashboard():
    with db() as c:
        uid=session['user_id']
        stats=dict(c.execute('SELECT COUNT(*) total, COALESCE(SUM(repair),0) repairs, SUM(CASE WHEN status="Analizado" THEN 1 ELSE 0 END) analyzed, SUM(CASE WHEN category LIKE "%deducible%" AND category NOT LIKE "%no deducible%" THEN 1 ELSE 0 END) deductible, SUM(CASE WHEN category LIKE "%límite%" OR category LIKE "%limite%" THEN 1 ELSE 0 END) limited, SUM(CASE WHEN category LIKE "%no deducible%" THEN 1 ELSE 0 END) nondeductible, SUM(CASE WHEN category LIKE "%condicionad%" THEN 1 ELSE 0 END) conditioned, SUM(CASE WHEN category LIKE "%revisión%" OR category LIKE "%revision%" OR category LIKE "%pendiente%" THEN 1 ELSE 0 END) review FROM cases WHERE user_id=?',(uid,)).fetchone())
        cats=c.execute('SELECT CASE WHEN lower(category) LIKE "%no deducible%" THEN "No deducible" WHEN lower(category) LIKE "%límite%" OR lower(category) LIKE "%limite%" THEN "Sujeto a límite" WHEN lower(category) LIKE "%condicionad%" THEN "Condicionado" WHEN lower(category) LIKE "%deducible%" THEN "Deducible" ELSE "Pendiente de revisión" END label,COUNT(*) n FROM cases WHERE user_id=? GROUP BY label ORDER BY label',(uid,)).fetchall()
        countries=c.execute('SELECT COALESCE(NULLIF(supplier_country,""),"No informado") country,COUNT(*) n FROM cases WHERE user_id=? GROUP BY supplier_country ORDER BY n DESC',(uid,)).fetchall()
        annex_names={row['name'].casefold() for row in c.execute('SELECT name FROM jurisdictions WHERE is_annex1=1').fetchall()}
        country_groups={'Anexo 1':0,'Nacional':0,'Otras jurisdicciones':0}
        identified_annex=set()
        for row in countries:
            country=row['country']
            if country.casefold() in annex_names:
                country_groups['Anexo 1']+=row['n']
                identified_annex.add(country.casefold())
            elif country.casefold() in {'perú','peru'}:
                country_groups['Nacional']+=row['n']
            else:
                country_groups['Otras jurisdicciones']+=row['n']
        special=c.execute('SELECT COUNT(*) total FROM cases ca JOIN jurisdictions j ON lower(trim(ca.supplier_country))=lower(trim(j.name)) WHERE ca.user_id=? AND j.is_annex1=1',(uid,)).fetchone()
        stats['special_jurisdiction']=special['total']
    return render_template('dashboard.html',stats=stats,cats=[dict(row) for row in cats],country_groups=country_groups,special_jurisdictions=len(identified_annex),identified_jurisdictions=sum(1 for row in countries if row['country']!='No informado'))

@app.route('/evaluar')
@login_required
def evaluar():
    return render_template('evaluar.html')

@app.route('/nuevo-analisis',methods=['GET','POST'])
@login_required
def nuevo_analisis():
    if request.method=='POST':
        f=request.form
        company=f.get('company','').strip()
        try:
            amount=float(f.get('amount') or 0)
            if not isfinite(amount) or amount < 0:
                raise ValueError
            tax_year=int(f.get('tax_year') or datetime.now().year)
            if tax_year < 2000 or tax_year > datetime.now().year + 1:
                raise ValueError
        except (ValueError, TypeError):
            flash('Ingresa un importe no negativo y un ejercicio gravable válido.','error')
            return render_template('case_form.html',editing=False,example=None)
        if not company:
            flash('Completa la empresa.','error')
            return render_template('case_form.html',editing=False,example=None)
        upload=request.files.get('document')
        if upload and upload.filename:
            if not valid_analysis_document(upload):
                flash('El archivo debe ser un PDF, JPG, JPEG, PNG o XLSX válido.','error')
                return render_template('case_form.html',editing=False,example=None)
        with db() as c:
            jurisdiction=c.execute('SELECT id FROM jurisdictions WHERE lower(name)=lower(?) AND is_annex1=1',(f.get('supplier_country','').strip(),)).fetchone()
        data={key:f.get(key,'').strip() for key in [
            'description','business_related','has_receipt','operation_type','payment_method',
            'supplier_name','supplier_country','supplier_address','supplier_type',
            'related_party','intermediary','preferential_regime','regime_known'
        ]}
        classification,reason,igv_note,review_amount,rule_refs=analyze_tax_operation(data,amount,bool(jurisdiction))
        status=determine_case_status(data,classification,review_amount,rule_refs)
        if not company:
            flash('Completa la empresa y un importe válido.','error')
        else:
            code='CAS-'+datetime.now().strftime('%Y%m%d')+'-'+uuid.uuid4().hex[:5].upper()
            with db() as c:
                cur=c.execute('INSERT INTO cases(code,user_id,company,ruc,category,description,amount,accepted,repair,status,operation_date,created_at,classification_reason,igv_note,operation_type,business_related,has_receipt,payment_method,tax_year,currency,supplier_name,supplier_country,supplier_address,supplier_type,related_party,intermediary,preferential_regime,regime_known,review_amount,rule_refs) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)',
                (code,session['user_id'],company,f.get('ruc'),classification,(f.get('operation_type','')+' — '+f.get('description','')).strip(' —'),amount,0,0,status,f.get('operation_date'),datetime.now().isoformat(timespec='seconds'),reason,igv_note,f.get('operation_type'),data['business_related'],data['has_receipt'],data['payment_method'],tax_year,f.get('currency','PEN'),data['supplier_name'],data['supplier_country'],data['supplier_address'],data['supplier_type'],data['related_party'],data['intermediary'],data['preferential_regime'],data['regime_known'],review_amount,rule_refs))
                case_id=cur.lastrowid
                if upload and upload.filename:
                    stored=uuid.uuid4().hex+'_'+secure_filename(upload.filename)
                    UPLOAD.mkdir(parents=True,exist_ok=True)
                    upload.save(UPLOAD/stored)
                    c.execute('INSERT INTO attachments(user_id,case_id,filename,original_name,created_at) VALUES(?,?,?,?,?)',(session['user_id'],case_id,stored,secure_filename(upload.filename),datetime.now().isoformat(timespec='seconds')))
            message=('Operación registrada como analizada. La clasificación es preliminar y no constituye una aprobación legal.' if status=='Analizado' else 'Operación registrada y clasificada preliminarmente. Revisa la ficha para completar el análisis tributario.')
            flash(message,'success')
            return redirect(url_for('ver_caso',case_id=case_id))
    examples={
        'publicidad': {'company':'Comercial Ejemplo S.A.C.','operation_type':'Publicidad','description':'Servicio de publicidad digital para promocionar productos y atraer clientes.','business_related':'si','has_receipt':'si','payment_method':'Transferencia','amount':'850.00'},
        'personal': {'company':'Comercial Ejemplo S.A.C.','operation_type':'Gasto personal','description':'Compra de un artículo para uso personal del titular, sin relación con la actividad de la empresa.','business_related':'no','has_receipt':'no','payment_method':'Efectivo','amount':'320.00'},
        'representacion': {'company':'Comercial Ejemplo S.A.C.','operation_type':'Representación','description':'Atención a clientes y proveedores con motivo de reuniones comerciales. Se conserva comprobante y relación de asistentes.','business_related':'si','has_receipt':'si','payment_method':'Tarjeta','amount':'1200.00'}
    }
    example=examples.get(request.args.get('ejemplo'))
    with db() as c:
        jurisdictions=c.execute('SELECT name FROM jurisdictions WHERE is_annex1=1 ORDER BY name').fetchall()
    return render_template('case_form.html',editing=False,example=example,jurisdictions=jurisdictions)

@app.route('/historial')
@login_required
def historial():
    active_tab=request.args.get('tab','operaciones')
    if active_tab not in {'operaciones','intereses'}:
        abort(400)
    q=request.args.get('q','').strip(); category=request.args.get('category',''); status=request.args.get('status','')
    country=request.args.get('country','').strip(); operation_type=request.args.get('operation_type','').strip()
    year=request.args.get('year','').strip(); analysis_date=request.args.get('analysis_date','').strip()
    interest_q=request.args.get('interest_q','').strip()
    interest_year=request.args.get('interest_year','').strip()
    try:
        interest_page=int(request.args.get('interest_page','1'))
    except ValueError:
        abort(400)
    if interest_page<1: abort(400)
    try:
        page=int(request.args.get('page','1'))
    except ValueError:
        abort(400)
    if page<1: abort(400)
    where=' WHERE user_id=?'; args=[session['user_id']]
    if q: where+=' AND (code LIKE ? OR company LIKE ?)'; args += [f'%{q}%',f'%{q}%']
    if category: where+=' AND category=?'; args.append(category)
    if status: where+=' AND status=?'; args.append(status)
    if country: where+=' AND supplier_country=?'; args.append(country)
    if operation_type: where+=' AND operation_type=?'; args.append(operation_type)
    if year:
        try:
            year_number=int(year)
        except ValueError:
            abort(400)
        where+=' AND tax_year=?'; args.append(year_number)
    if analysis_date:
        try:
            datetime.strptime(analysis_date,'%Y-%m-%d')
        except ValueError:
            abort(400)
        where+=" AND COALESCE(NULLIF(operation_date,''),substr(created_at,1,10))=?"
        args.append(analysis_date)
    per_page=5
    with db() as c:
        total_filtered=c.execute('SELECT COUNT(*) total FROM cases'+where,args).fetchone()['total']
        page_count=max(1,(total_filtered+per_page-1)//per_page)
        if page>page_count: abort(404)
        cases=c.execute('SELECT * FROM cases'+where+' ORDER BY id DESC LIMIT ? OFFSET ?',(*args,per_page,(page-1)*per_page)).fetchall()
        stats=c.execute('''SELECT COUNT(*) total,
            COALESCE(SUM(CASE WHEN status='Analizado' AND COALESCE(repair,0)<=0 THEN 1 ELSE 0 END),0) completed,
            COALESCE(SUM(CASE WHEN COALESCE(status,'') NOT IN ('Analizado','Con observaciones') AND COALESCE(repair,0)<=0 THEN 1 ELSE 0 END),0) evaluating,
            COALESCE(SUM(CASE WHEN status='Con observaciones' OR COALESCE(repair,0)>0 THEN 1 ELSE 0 END),0) observations
            FROM cases WHERE user_id=?''',(session['user_id'],)).fetchone()
        batches=c.execute('SELECT b.*,COUNT(DISTINCT ca.id) total FROM batches b LEFT JOIN cases ca ON ca.batch_id=b.id WHERE b.user_id=? GROUP BY b.id ORDER BY b.id DESC',(session['user_id'],)).fetchall()
        companies=c.execute('SELECT company,COUNT(*) total,SUM(amount) amount FROM cases WHERE user_id=? GROUP BY company ORDER BY company',(session['user_id'],)).fetchall()
        countries=c.execute('SELECT DISTINCT supplier_country FROM cases WHERE user_id=? AND supplier_country IS NOT NULL AND supplier_country<>"" ORDER BY supplier_country',(session['user_id'],)).fetchall()
        operation_types=c.execute('SELECT DISTINCT operation_type FROM cases WHERE user_id=? AND operation_type IS NOT NULL AND operation_type<>"" ORDER BY operation_type',(session['user_id'],)).fetchall()
        years=c.execute('SELECT DISTINCT tax_year FROM cases WHERE user_id=? AND tax_year IS NOT NULL ORDER BY tax_year DESC',(session['user_id'],)).fetchall()
        categories=c.execute('SELECT DISTINCT category FROM cases WHERE user_id=? ORDER BY category',(session['user_id'],)).fetchall()
        interest_where=' WHERE user_id=?'; interest_args=[session['user_id']]
        if interest_q:
            interest_where+=' AND (company LIKE ? OR CAST(exercise_year AS TEXT) LIKE ?)'
            interest_args.extend((f'%{interest_q}%',f'%{interest_q}%'))
        if interest_year:
            try:
                interest_year_number=int(interest_year)
            except ValueError:
                abort(400)
            interest_where+=' AND exercise_year=?'; interest_args.append(interest_year_number)
        total_interest_calculations=c.execute('SELECT COUNT(*) total FROM interest_calculations'+interest_where,interest_args).fetchone()['total']
        interest_page_count=max(1,(total_interest_calculations+per_page-1)//per_page)
        if active_tab=='intereses' and interest_page>interest_page_count: abort(404)
        interest_calculations=c.execute(
            'SELECT id,company,exercise_year,created_at FROM interest_calculations'+interest_where+
            ' ORDER BY id DESC LIMIT ? OFFSET ?',
            (*interest_args,per_page,(interest_page-1)*per_page),
        ).fetchall()
        interest_years=c.execute(
            'SELECT DISTINCT exercise_year FROM interest_calculations WHERE user_id=? ORDER BY exercise_year DESC',
            (session['user_id'],),
        ).fetchall()
    window_start=max(1,page-2); window_end=min(page_count,window_start+4); window_start=max(1,window_end-4)
    interest_window_start=max(1,interest_page-2); interest_window_end=min(interest_page_count,interest_window_start+4); interest_window_start=max(1,interest_window_end-4)
    return render_template('historial.html',cases=cases,batches=batches,companies=companies,q=q,category=category,status=status,country=country,operation_type=operation_type,year=year,analysis_date=analysis_date,countries=countries,operation_types=operation_types,categories=categories,years=years,stats=stats,page=page,page_count=page_count,page_numbers=range(window_start,window_end+1),total_filtered=total_filtered,range_start=(page-1)*per_page+1 if total_filtered else 0,range_end=min(page*per_page,total_filtered),active_tab=active_tab,interest_calculations=interest_calculations,interest_q=interest_q,interest_year=interest_year,interest_years=interest_years,interest_page=interest_page,interest_page_count=interest_page_count,interest_page_numbers=range(interest_window_start,interest_window_end+1),total_interest_calculations=total_interest_calculations,interest_range_start=(interest_page-1)*per_page+1 if total_interest_calculations else 0,interest_range_end=min(interest_page*per_page,total_interest_calculations))

@app.route('/caso/<int:case_id>')
@login_required
def ver_caso(case_id):
    case=owned_case(case_id)
    if not case: abort(404)
    with db() as c:
        files=c.execute('SELECT * FROM attachments WHERE case_id=? AND user_id=?',(case_id,session['user_id'])).fetchall()
        revisions=c.execute('SELECT created_at FROM case_revisions WHERE case_id=? AND user_id=? ORDER BY id DESC',(case_id,session['user_id'])).fetchall()
    return render_template('case_detail.html',case=case,files=files,revisions=revisions)

@app.route('/archivo/<int:attachment_id>')
@login_required
def descargar_adjunto(attachment_id):
    with db() as c:
        attachment=c.execute('SELECT filename,original_name FROM attachments WHERE id=? AND user_id=?',(attachment_id,session['user_id'])).fetchone()
    if not attachment:
        abort(404)
    filename=Path(attachment['filename']).name
    if filename!=attachment['filename']:
        abort(404)
    return send_from_directory(UPLOAD,filename,as_attachment=True,download_name=attachment['original_name'])

@app.route('/caso/<int:case_id>/editar',methods=['GET','POST'])
@login_required
def editar_caso(case_id):
    case=owned_case(case_id)
    if not case: abort(404)
    if request.method=='POST':
        f=request.form
        upload=request.files.get('document')
        try:
            amount=float(f.get('amount') or 0)
            tax_year=int(f.get('tax_year') or case['tax_year'] or datetime.now().year)
            if not isfinite(amount) or amount < 0 or tax_year < 2000 or tax_year > datetime.now().year + 1:
                raise ValueError
        except (ValueError, TypeError):
            flash('Ingresa un importe no negativo y un ejercicio gravable válido.','error')
            return render_template('case_form.html',case=case,editing=True,jurisdictions=[])
        if upload and upload.filename:
            if not valid_analysis_document(upload):
                flash('El archivo debe ser un PDF, JPG, JPEG, PNG o XLSX válido.','error')
                return render_template('case_form.html',case=case,editing=True,jurisdictions=[])
        data={key:f.get(key,'').strip() for key in [
            'description','business_related','has_receipt','operation_type','payment_method',
            'supplier_name','supplier_country','supplier_address','supplier_type',
            'related_party','intermediary','preferential_regime','regime_known'
        ]}
        with db() as c:
            jurisdiction=c.execute('SELECT id FROM jurisdictions WHERE lower(name)=lower(?) AND is_annex1=1',(data['supplier_country'],)).fetchone()
            classification,reason,igv_note,review_amount,rule_refs=analyze_tax_operation(data,amount,bool(jurisdiction))
            status=determine_case_status(data,classification,review_amount,rule_refs)
            c.execute('INSERT INTO case_revisions(case_id,user_id,snapshot,created_at) VALUES(?,?,?,?)',(case_id,session['user_id'],json.dumps(dict(case),ensure_ascii=False),datetime.now().isoformat(timespec='seconds')))
            c.execute('UPDATE cases SET company=?,ruc=?,category=?,description=?,amount=?,status=?,operation_date=?,classification_reason=?,igv_note=?,operation_type=?,business_related=?,has_receipt=?,payment_method=?,tax_year=?,currency=?,supplier_name=?,supplier_country=?,supplier_address=?,supplier_type=?,related_party=?,intermediary=?,preferential_regime=?,regime_known=?,review_amount=?,rule_refs=? WHERE id=? AND user_id=?',(f.get('company'),f.get('ruc'),classification,f.get('description'),amount,status,f.get('operation_date'),reason,igv_note,f.get('operation_type'),data['business_related'],data['has_receipt'],data['payment_method'],tax_year,f.get('currency','PEN'),data['supplier_name'],data['supplier_country'],data['supplier_address'],data['supplier_type'],data['related_party'],data['intermediary'],data['preferential_regime'],data['regime_known'],review_amount,rule_refs,case_id,session['user_id']))
            if upload and upload.filename:
                stored=uuid.uuid4().hex+'_'+secure_filename(upload.filename)
                UPLOAD.mkdir(parents=True,exist_ok=True)
                upload.save(UPLOAD/stored)
                c.execute('INSERT INTO attachments(user_id,case_id,filename,original_name,created_at) VALUES(?,?,?,?,?)',(session['user_id'],case_id,stored,secure_filename(upload.filename),datetime.now().isoformat(timespec='seconds')))
        flash('Caso actualizado.','success'); return redirect(url_for('ver_caso',case_id=case_id))
    with db() as c:
        jurisdictions=c.execute('SELECT name FROM jurisdictions WHERE is_annex1=1 ORDER BY name').fetchall()
    return render_template('case_form.html',case=case,editing=True,jurisdictions=jurisdictions)

@app.post('/caso/<int:case_id>/eliminar')
@login_required
def eliminar_caso(case_id):
    with db() as c:
        row=c.execute('SELECT id FROM cases WHERE id=? AND user_id=?',(case_id,session['user_id'])).fetchone()
        if not row: abort(404)
        files=c.execute('SELECT filename FROM attachments WHERE case_id=? AND user_id=?',(case_id,session['user_id'])).fetchall()
        report_files=c.execute('SELECT filename FROM reports WHERE case_id=? AND user_id=?',(case_id,session['user_id'])).fetchall()
        c.execute('DELETE FROM cases WHERE id=? AND user_id=?',(case_id,session['user_id']))
    for x in files: safe_unlink(UPLOAD/x['filename'])
    for report in report_files: safe_unlink_report(report['filename'])
    flash('Caso eliminado.','success'); return redirect(url_for('historial'))

def safe_unlink(path):
    try: Path(path).resolve().relative_to(UPLOAD.resolve()); Path(path).unlink(missing_ok=True)
    except (ValueError,OSError): pass

def safe_unlink_report(filename):
    if not filename or Path(filename).name!=filename:
        return
    try:
        path=REPORT_DIR/filename
        path.resolve().relative_to(REPORT_DIR.resolve())
        path.unlink(missing_ok=True)
    except (ValueError,OSError):
        app.logger.warning('No se pudo eliminar el informe guardado %s.',filename)

@app.route('/importaciones',methods=['GET','POST'])
@login_required
def importaciones():
    if request.method=='POST':
        f=request.files.get('file')
        if not f or not f.filename: flash('Selecciona un archivo.','error'); return redirect(url_for('importaciones'))
        ext=f.filename.rsplit('.',1)[-1].lower() if '.' in f.filename else ''
        if ext not in ALLOWED: flash('Formato no permitido.','error'); return redirect(url_for('importaciones'))
        batch_code='IMP-'+datetime.now().strftime('%Y%m%d')+'-'+uuid.uuid4().hex[:5].upper(); stored=uuid.uuid4().hex+'_'+secure_filename(f.filename); UPLOAD.mkdir(parents=True,exist_ok=True); f.save(UPLOAD/stored)
        with db() as c:
            cur=c.execute('INSERT INTO batches(batch_code,user_id,filename,file_type,created_at) VALUES(?,?,?,?,?)',(batch_code,session['user_id'],f.filename,ext,datetime.now().isoformat(timespec='seconds'))); bid=cur.lastrowid
            c.execute('INSERT INTO attachments(user_id,batch_id,filename,original_name,created_at) VALUES(?,?,?,?,?)',(session['user_id'],bid,stored,f.filename,datetime.now().isoformat(timespec='seconds')))
            rows=[]
            try:
                if ext=='csv':
                    with open(UPLOAD/stored,encoding='utf-8-sig',newline='') as fh:
                        rows=list(csv.DictReader(fh))
                elif ext=='xlsx':
                    from openpyxl import load_workbook
                    wb=load_workbook(UPLOAD/stored,data_only=True,read_only=True)
                    ws=wb.active
                    values=list(ws.iter_rows(values_only=True))
                    if values:
                        headers=[str(x or '').strip().lower() for x in values[0]]
                        rows=[dict(zip(headers,row)) for row in values[1:] if any(v is not None for v in row)]
                elif ext=='xls':
                    import pandas as pd
                    frame=pd.read_excel(UPLOAD/stored).fillna('')
                    rows=frame.to_dict(orient='records')
                for row in rows:
                    low={str(k).strip().lower():v for k,v in row.items()}
                    company=str(low.get('empresa') or low.get('company') or 'Importado sin empresa').strip()
                    desc=str(low.get('descripcion') or low.get('descripción') or low.get('description') or '').strip()
                    kind=str(low.get('tipo_operacion') or low.get('tipo de operacion') or low.get('tipo de operación') or 'Otro')
                    related=str(low.get('relacionado_negocio') or low.get('relacionado con el negocio') or 'no_se').lower()
                    receipt=str(low.get('comprobante') or 'pendiente').lower()
                    payment=str(low.get('medio_pago') or low.get('medio de pago') or '')
                    related_party=str(low.get('parte_vinculada') or low.get('related_party') or 'desconocido').strip().lower()
                    preferential_regime=str(low.get('regimen_preferencial') or low.get('preferential_regime') or 'desconocido').strip().lower()
                    try: amount=float(str(low.get('importe') or low.get('monto') or 0).replace(',',''))
                    except (ValueError,TypeError): amount=0
                    classification,reason,igv_note=classify_operation(desc,related,receipt,kind,payment)
                    analysis_data={
                        'description':desc,'business_related':related,'has_receipt':receipt,
                        'related_party':related_party,'preferential_regime':preferential_regime,
                    }
                    status=determine_case_status(analysis_data,classification,0,'')
                    code='CAS-'+uuid.uuid4().hex[:8].upper()
                    c.execute('INSERT INTO cases(code,user_id,batch_id,company,ruc,category,description,amount,accepted,repair,status,operation_date,created_at,classification_reason,igv_note,operation_type,business_related,has_receipt,payment_method,related_party,preferential_regime) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)',
                    (code,session['user_id'],bid,company,str(low.get('ruc') or ''),classification,(kind+' — '+desc).strip(' —'),amount,0,0,status,str(low.get('fecha') or low.get('date') or ''),datetime.now().isoformat(timespec='seconds'),reason,igv_note,kind,related,receipt,payment,related_party,preferential_regime))
            except Exception as exc:
                app.logger.warning('No se pudieron convertir filas del archivo %s: %s', f.filename, exc)
        flash('Archivo incorporado al historial. Si es CSV o Excel compatible, sus filas se registran como operaciones para clasificación preliminar.','success'); return redirect(url_for('historial'))
    return render_template('import.html')

@app.post('/empresa/eliminar')
@login_required
def eliminar_empresa():
    company=request.form.get('company','').strip()
    with db() as c:
        rows=c.execute('SELECT id FROM cases WHERE user_id=? AND company=?',(session['user_id'],company)).fetchall()
        if not rows: abort(404)
        ids=[r['id'] for r in rows]
        placeholders=','.join('?' for _ in ids)
        files=c.execute(f'SELECT filename FROM attachments WHERE user_id=? AND case_id IN ({placeholders})',(session['user_id'],*ids)).fetchall()
        report_files=c.execute(f'SELECT filename FROM reports WHERE user_id=? AND case_id IN ({placeholders})',(session['user_id'],*ids)).fetchall()
        c.execute(f'DELETE FROM cases WHERE user_id=? AND id IN ({placeholders})',(session['user_id'],*ids))
    for item in files: safe_unlink(UPLOAD/item['filename'])
    for report in report_files: safe_unlink_report(report['filename'])
    flash('Se eliminaron los casos de la empresa seleccionada. Los bloques de importación y otros casos permanecen.','success')
    return redirect(url_for('historial'))

@app.post('/bloque/<int:batch_id>/eliminar')
@login_required
def eliminar_bloque(batch_id):
    with db() as c:
        b=c.execute('SELECT * FROM batches WHERE id=? AND user_id=?',(batch_id,session['user_id'])).fetchone()
        if not b: abort(404)
        files=c.execute('SELECT filename FROM attachments WHERE batch_id=? AND user_id=?',(batch_id,session['user_id'])).fetchall()
        report_files=c.execute('SELECT r.filename FROM reports r JOIN cases ca ON ca.id=r.case_id WHERE ca.batch_id=? AND r.user_id=?',(batch_id,session['user_id'])).fetchall()
        # Los casos del bloque se eliminan explícitamente; los casos manuales no se tocan.
        c.execute('DELETE FROM cases WHERE batch_id=? AND user_id=?',(batch_id,session['user_id']))
        c.execute('DELETE FROM attachments WHERE batch_id=? AND user_id=?',(batch_id,session['user_id']))
        c.execute('DELETE FROM batches WHERE id=? AND user_id=?',(batch_id,session['user_id']))
    for x in files: safe_unlink(UPLOAD/x['filename'])
    for report in report_files: safe_unlink_report(report['filename'])
    flash('Bloque de importación eliminado con sus registros asociados.','success'); return redirect(url_for('historial'))

@app.post('/historial/eliminar-todo')
@login_required
def eliminar_todo():
    uid=session['user_id']
    with db() as c:
        files=c.execute('SELECT filename FROM attachments WHERE user_id=?',(uid,)).fetchall()
        report_files=c.execute('SELECT filename FROM reports WHERE user_id=?',(uid,)).fetchall()
        c.execute('DELETE FROM cases WHERE user_id=?',(uid,)); c.execute('DELETE FROM attachments WHERE user_id=?',(uid,)); c.execute('DELETE FROM batches WHERE user_id=?',(uid,)); c.execute('DELETE FROM reports WHERE user_id=?',(uid,))
    for x in files: safe_unlink(UPLOAD/x['filename'])
    for report in report_files: safe_unlink_report(report['filename'])
    flash('Se eliminó todo tu historial. Tu cuenta y configuración permanecen intactas.','success'); return redirect(url_for('historial'))

@app.route('/modulo/<slug>')
@login_required
def modulo(slug):
    return redirect(url_for('evaluar'))

@app.route('/normativa')
@login_required
def normativa():
    return render_template(
        'normativa.html',
        guide_articles=TAX_GUIDE_ARTICLES,
        guide_categories=TAX_GUIDE_CATEGORIES,
    )

@app.route('/jurisdicciones',methods=['GET','POST'])
@login_required
def jurisdicciones():
    if request.method=='POST':
        f=request.form
        action=f.get('action','add')
        name=f.get('name','').strip()
        if not name or len(name)>120:
            flash('Ingresa una denominación válida (máximo 120 caracteres).','error')
            return redirect(url_for('jurisdicciones'))
        updated=datetime.now().isoformat(timespec='seconds')
        try:
            latitude=float(f['latitude']) if f.get('latitude','').strip() else None
            longitude=float(f['longitude']) if f.get('longitude','').strip() else None
            if ((latitude is not None and (not isfinite(latitude) or not -90<=latitude<=90))
                    or (longitude is not None and (not isfinite(longitude) or not -180<=longitude<=180))):
                raise ValueError
        except ValueError:
            flash('Las coordenadas deben estar dentro de los rangos geográficos válidos.','error')
            return redirect(url_for('jurisdicciones'))
        values=(name,f.get('official_name','').strip() or name,
                f.get('jurisdiction_type','País o territorio').strip() or 'País o territorio',
                1 if f.get('is_annex1')=='on' else 0,
                f.get('legal_basis','').strip(),
                f.get('effective_from','').strip(),
                f.get('source','').strip() or ANNEX_SOURCE,
                latitude,longitude,updated)
        try:
            with db() as c:
                if action=='edit':
                    jurisdiction_id=int(f.get('jurisdiction_id',''))
                    cur=c.execute('UPDATE jurisdictions SET name=?,official_name=?,jurisdiction_type=?,is_annex1=?,legal_basis=?,effective_from=?,source=?,latitude=?,longitude=?,updated_at=? WHERE id=?',(*values,jurisdiction_id))
                    if cur.rowcount==0: abort(404)
                    c.execute('INSERT INTO jurisdiction_versions(jurisdiction_id,name,official_name,jurisdiction_type,is_annex1,legal_basis,effective_from,source,latitude,longitude,changed_by,created_at) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)',(jurisdiction_id,*values[:9],session['user_id'],updated))
                    flash('Jurisdicción actualizada. La fecha y fuente registradas permiten documentar la versión revisada.','success')
                else:
                    cur=c.execute('INSERT INTO jurisdictions(name,official_name,jurisdiction_type,is_annex1,legal_basis,effective_from,source,latitude,longitude,updated_at) VALUES(?,?,?,?,?,?,?,?,?,?)',values)
                    c.execute('INSERT INTO jurisdiction_versions(jurisdiction_id,name,official_name,jurisdiction_type,is_annex1,legal_basis,effective_from,source,latitude,longitude,changed_by,created_at) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)',(cur.lastrowid,*values[:9],session['user_id'],updated))
                    flash('Jurisdicción agregada a la lista editable. Valida su vigencia oficial antes de usarla en una conclusión.','success')
        except (sqlite3.IntegrityError,ValueError):
            flash('No se pudo guardar: revisa que el nombre no esté duplicado y que los datos sean válidos.','error')
        return redirect(url_for('jurisdicciones'))
    q=request.args.get('q','').strip()
    with db() as c:
        rows=c.execute('SELECT j.*, (SELECT COUNT(*) FROM cases ca WHERE lower(ca.supplier_country)=lower(j.name) AND ca.user_id=?) operations, (SELECT COUNT(*) FROM jurisdiction_versions jv WHERE jv.jurisdiction_id=j.id) version_count FROM jurisdictions j WHERE j.name LIKE ? OR j.official_name LIKE ? ORDER BY j.is_annex1 DESC,j.name',(session['user_id'],f'%{q}%',f'%{q}%')).fetchall()
        versions=c.execute('SELECT name,effective_from,source,created_at,is_annex1 FROM jurisdiction_versions ORDER BY id DESC LIMIT 20').fetchall()
        assessments=c.execute('SELECT * FROM regime_assessments WHERE user_id=? ORDER BY id DESC LIMIT 5',(session['user_id'],)).fetchall()
    map_points=[{'name':row['name'],'lat':row['latitude'],'lng':row['longitude']} for row in rows if row['latitude'] is not None and row['longitude'] is not None]
    return render_template('jurisdictions.html',jurisdictions=rows,q=q,assessments=assessments,versions=versions,annex_source=ANNEX_SOURCE,annex_versions=ANNEX_VERSIONS,map_points=map_points)

@app.post('/regimenes/evaluar')
@login_required
def evaluar_regimen():
    f=request.form
    regime=f.get('regime_name','').strip()
    if not regime:
        flash('Indica el nombre del régimen que deseas evaluar.','error')
        return redirect(url_for('jurisdicciones'))
    keys=['transparency','information_exchange','effective_tax','economic_substance','access_conditions']
    answers={key:f.get(key,'desconocido') for key in keys}
    if any(value not in {'si','no','desconocido'} for value in answers.values()):
        flash('Revisa las respuestas de los criterios.','error')
        return redirect(url_for('jurisdicciones'))
    result='Pendiente de revisión normativa: las respuestas son indicios documentales y no determinan por sí solas la existencia de un régimen fiscal preferencial.'
    with db() as c:
        c.execute('INSERT INTO regime_assessments(user_id,regime_name,jurisdiction,answers,result,created_at) VALUES(?,?,?,?,?,?)',(session['user_id'],regime,f.get('jurisdiction','').strip(),json.dumps(answers,ensure_ascii=False),result,datetime.now().isoformat(timespec='seconds')))
    flash('Evaluación registrada como pendiente de validación conforme a los artículos 86 y 87 del Reglamento.','success')
    return redirect(url_for('jurisdicciones'))

@app.route('/intereses-ebitda',methods=['GET','POST'])
@login_required
def intereses_ebitda():
    result=None
    form_values={}
    loaded_calculation=request.args.get('calculation_id','').strip() if request.method=='GET' else ''
    if request.method=='POST':
        f=request.form
        form_values=f.to_dict(flat=True)
        posted_carry_years=f.getlist('carry_year[]')
        posted_carry_amounts=f.getlist('carried_interest[]')
        if posted_carry_years or posted_carry_amounts:
            form_values['carry_lots']=[
                {'source_year':source_year,'amount':amount}
                for source_year,amount in zip(posted_carry_years,posted_carry_amounts)
            ]
        try:
            year=int(f.get('exercise_year',''))
            if year<2021 or year>datetime.now().year+1:
                raise ValueError('El cálculo del límite EBITDA del 30% se aplica desde el ejercicio 2021; ejercicios anteriores requieren revisar sus reglas históricas.')
            keys=[
                'prior_taxable_income','prior_losses','prior_interest_expense',
                'prior_interest_income','prior_interest_nondeductible',
                'prior_depreciation','prior_amortization',
                'current_interest_expense','current_interest_income',
                'current_exempt_interest_income','excluded_exempt_interest_income',
            ]
            amounts={key:parse_interest_amount(f.get(key)) for key in keys}
            prior_net_interest=max(
                amounts['prior_interest_expense']-amounts['prior_interest_income'],
                Decimal('0'),
            )
            if amounts['prior_interest_nondeductible']>prior_net_interest:
                raise ValueError('Los intereses no deducidos del ejercicio anterior no pueden superar su interés neto calculado.')
            if amounts['excluded_exempt_interest_income']>amounts['current_exempt_interest_income']:
                raise ValueError('El importe de intereses exonerados/inafectos excluido no puede superar el total ingresado.')

            carry_years=f.getlist('carry_year[]')
            carry_amounts=f.getlist('carried_interest[]')
            if not carry_years and not carry_amounts:
                carry_years=[f.get('carry_year','').strip()]
                carry_amounts=[f.get('carried_interest','').strip()]
            if len(carry_years)!=len(carry_amounts):
                raise ValueError('Revisa los ejercicios e importes de los arrastres.')
            form_values['carry_lots']=[
                {'source_year':source_year,'amount':amount}
                for source_year,amount in zip(carry_years,carry_amounts)
            ]
            carry_lots=[]
            for year_text,amount_text in zip(carry_years,carry_amounts):
                year_text=year_text.strip()
                amount_text=amount_text.strip()
                if not year_text and not amount_text:
                    continue
                if not year_text or not amount_text:
                    raise ValueError('Cada arrastre debe incluir importe y ejercicio de origen.')
                carry_year=int(year_text)
                carry_amount=parse_interest_amount(amount_text)
                if carry_year<2000 or carry_year>=year:
                    raise ValueError('El ejercicio de origen del arrastre debe ser anterior al ejercicio evaluado.')
                if carry_amount:
                    carry_lots.append({'source_year':carry_year,'amount':carry_amount})
            carry_lots.sort(key=lambda lot:lot['source_year'])

            company=f.get('company','').strip()
            if not company:
                raise ValueError('Indica la empresa que se está analizando.')

            exception_type=f.get('exception_type','none').strip()
            if f.get('exception_confirmed')=='si' and exception_type=='none':
                exception_type='unclassified'
            if exception_type not in {'none'}|set(INTEREST_EXCEPTIONS):
                raise ValueError('Selecciona una excepción reconocida o deja la evaluación pendiente.')
            exception_detail=f.get('exception_detail','').strip()
            if exception_type!='none' and not exception_detail:
                raise ValueError('Describe la excepción potencial y la documentación que debe validarse.')
            net_income_uit=None
            if exception_type=='income_threshold':
                net_income_uit=parse_interest_amount(f.get('net_income_uit'))
            special_interest_amount=Decimal('0')
            bond_check={
                'primary_offer':f.get('qualified_bond_primary_offer','desconocido'),
                'nominative':f.get('qualified_bond_nominative','desconocido'),
                'unrelated_investors':0,
                'criteria_met':False,
            }
            if exception_type in {'project_assets','qualified_bonds'}:
                special_interest_amount=parse_interest_amount(f.get('special_interest_amount'))
                if special_interest_amount>amounts['current_interest_expense']:
                    raise ValueError('El importe de intereses asociados a la excepción no puede superar los gastos actuales.')
            if exception_type=='qualified_bonds':
                if bond_check['primary_offer'] not in {'si','no','desconocido'} or bond_check['nominative'] not in {'si','no','desconocido'}:
                    raise ValueError('Indica el estado de cada condición de la emisión de valores.')
                bond_check['unrelated_investors']=int(f.get('qualified_bond_unrelated_investors',''))
                if bond_check['unrelated_investors']<0:
                    raise ValueError('El número de inversionistas no puede ser negativo.')
                bond_check['criteria_met']=(
                    bond_check['primary_offer']=='si'
                    and bond_check['nominative']=='si'
                    and bond_check['unrelated_investors']>=5
                )
        except (ValueError,TypeError) as error:
            flash(str(error) or 'Completa la empresa, el ejercicio y todos los importes con valores válidos.','error')
            return render_template('ebitda.html',result=None,form_values=form_values)

        prior_tax_base=max(amounts['prior_taxable_income']-amounts['prior_losses'],Decimal('0'))
        prior_interest_computable=max(prior_net_interest-amounts['prior_interest_nondeductible'],Decimal('0'))
        ebitda=prior_tax_base+prior_interest_computable+amounts['prior_depreciation']+amounts['prior_amortization']
        limit=ebitda*Decimal('0.30')
        current_interest_raw=amounts['current_interest_expense']-amounts['current_interest_income']
        current_net_interest=max(current_interest_raw,Decimal('0'))

        eligible_lots=[]
        expired_lots=[]
        for lot in carry_lots:
            lot['expiry_year']=lot['source_year']+4
            if year<=lot['expiry_year']:
                eligible_lots.append(lot)
            else:
                expired_lots.append(lot)
        eligible_carry=sum((lot['amount'] for lot in eligible_lots),Decimal('0'))
        expired_carry=sum((lot['amount'] for lot in expired_lots),Decimal('0'))
        available_before_cap=current_net_interest+eligible_carry
        allowed_before_exempt=min(available_before_cap,limit)
        eligible_exempt_interest_income=(
            amounts['current_exempt_interest_income']-amounts['excluded_exempt_interest_income']
        )
        exempt_offset=min(allowed_before_exempt,eligible_exempt_interest_income)
        allowed_total=max(allowed_before_exempt-exempt_offset,Decimal('0'))

        carry_remaining_to_allocate=allowed_total
        carry_used=Decimal('0')
        for lot in eligible_lots:
            lot['used']=min(lot['amount'],carry_remaining_to_allocate)
            lot['remaining']=lot['amount']-lot['used']
            carry_used+=lot['used']
            carry_remaining_to_allocate-=lot['used']
        allowed_current=min(current_net_interest,max(allowed_total-carry_used,Decimal('0')))
        carry_remaining=sum((lot['remaining'] for lot in eligible_lots),Decimal('0'))
        excess_current=max(current_net_interest-allowed_current,Decimal('0'))
        excess_current_by_limit=max(current_net_interest-min(current_net_interest,max(limit-eligible_carry,Decimal('0'))),Decimal('0'))
        exception_status=evaluate_interest_exception(exception_type,net_income_uit,bond_check)
        status='Cálculo aritmético preliminar. Verifica causalidad, devengo, sustento y la norma aplicable al ejercicio antes de determinar la deducción.'
        if year==2021:
            status+=' El ejercicio 2021 tiene una regla transitoria específica para el EBITDA 2020 (D.S. N.º 402-2021-EF); confirma su aplicación antes de usar este resultado.'
        if exception_type!='none':
            status+=' Se conserva el escenario ordinario como referencia; la excepción informada y su efecto deben validarse documentalmente antes de alterar el límite o la deducción.'
        if amounts['current_exempt_interest_income']:
            status+=' Se ha reflejado el ajuste aritmético por ingresos exonerados/inafectos; valida su clasificación legal y cualquier exclusión aplicable.'
        if any(lot['amount'] for lot in expired_lots):
            status+=' Los arrastres vencidos se excluyeron del importe disponible.'

        raw_inputs={**{key:interest_amount_number(value) for key,value in amounts.items()},
                    'carry_lots':[{'source_year':lot['source_year'],'amount':interest_amount_number(lot['amount'])} for lot in carry_lots],
                    'exception_type':exception_type,'exception_detail':exception_detail,
                    'net_income_uit':interest_amount_number(net_income_uit) if net_income_uit is not None else None,
                    'special_interest_amount':interest_amount_number(special_interest_amount),
                    'qualified_bond_primary_offer':bond_check['primary_offer'],
                    'qualified_bond_nominative':bond_check['nominative'],
                    'qualified_bond_unrelated_investors':bond_check['unrelated_investors']}
        results={
            'prior_tax_base':interest_amount_number(prior_tax_base),
            'prior_net_interest':interest_amount_number(prior_net_interest),
            'prior_interest_computable':interest_amount_number(prior_interest_computable),
            'ebitda':interest_amount_number(ebitda),'limit':interest_amount_number(limit),
            'current_interest_raw':interest_amount_number(current_interest_raw),
            'current_net_interest':interest_amount_number(current_net_interest),
            'current_interest_expense':interest_amount_number(amounts['current_interest_expense']),
            'current_interest_income':interest_amount_number(amounts['current_interest_income']),
            'current_exempt_interest_income':interest_amount_number(amounts['current_exempt_interest_income']),
            'excluded_exempt_interest_income':interest_amount_number(amounts['excluded_exempt_interest_income']),
            'eligible_exempt_interest_income':interest_amount_number(eligible_exempt_interest_income),
            'exempt_interest_offset':interest_amount_number(exempt_offset),
            'allowed_before_exempt':interest_amount_number(allowed_before_exempt),
            'allowed_current':interest_amount_number(allowed_current),
            'allowed_carry':interest_amount_number(carry_used),
            'deductible_total':interest_amount_number(allowed_total),
            'excess_current':interest_amount_number(excess_current),
            'excess_current_by_limit':interest_amount_number(excess_current_by_limit),
            'carry_remaining':interest_amount_number(carry_remaining),
            'expired_carry':interest_amount_number(expired_carry),
            'carry_lots':[{'source_year':lot['source_year'],'expiry_year':lot['expiry_year'],
                           'amount':interest_amount_number(lot['amount']),
                           'used':interest_amount_number(lot.get('used',Decimal('0'))),
                           'remaining':interest_amount_number(lot.get('remaining',lot['amount']))}
                          for lot in eligible_lots+expired_lots],
            'exception_type':exception_type,'exception_label':INTEREST_EXCEPTIONS.get(exception_type,'Ninguna declarada'),
            'exception_status':exception_status,'exception_detail':exception_detail,
            'net_income_uit':interest_amount_number(net_income_uit) if net_income_uit is not None else None,
            'special_interest_amount':interest_amount_number(special_interest_amount),
            'qualified_bond_check':bond_check,
            'status':status,
        }
        inputs=raw_inputs
        with db() as c:
            saved=c.execute('INSERT INTO interest_calculations(user_id,company,exercise_year,inputs,results,created_at) VALUES(?,?,?,?,?,?)',(session['user_id'],company,year,json.dumps(inputs,ensure_ascii=False),json.dumps(results,ensure_ascii=False),datetime.now().isoformat(timespec='seconds')))
            calculation_id=saved.lastrowid
        result={**results,'company':company,'exercise_year':year,'calculation_id':calculation_id}
    elif loaded_calculation:
        try:
            calculation_id=int(loaded_calculation)
        except ValueError:
            abort(400)
        with db() as c:
            saved=c.execute('SELECT id,company,exercise_year,inputs,results FROM interest_calculations WHERE id=? AND user_id=?',(calculation_id,session['user_id'])).fetchone()
        if not saved:
            abort(404)
        form_values,restored_results=restore_interest_record(
            json.loads(saved['inputs']),json.loads(saved['results']),saved['exercise_year'],
        )
        form_values.setdefault('exception_type',restored_results['exception_type'])
        result={**restored_results,'company':saved['company'],
                'exercise_year':saved['exercise_year'],'calculation_id':saved['id']}
    return render_template('ebitda.html',result=result,form_values=form_values)

@app.post('/intereses-ebitda/<int:calculation_id>/eliminar')
@login_required
def eliminar_calculo_intereses(calculation_id):
    with db() as c:
        saved=c.execute(
            'SELECT id FROM interest_calculations WHERE id=? AND user_id=?',
            (calculation_id,session['user_id']),
        ).fetchone()
        if not saved:
            abort(404)
        c.execute(
            'DELETE FROM interest_calculations WHERE id=? AND user_id=?',
            (calculation_id,session['user_id']),
        )
    flash('Cálculo de intereses y EBITDA eliminado.','success')
    return redirect(url_for(
        'historial',tab='intereses',
        interest_q=request.form.get('interest_q','').strip(),
        interest_year=request.form.get('interest_year','').strip(),
    ))

@app.route('/informes/generar.pdf')
@login_required
def informe_resumen_pdf():
    company=request.args.get('company','').strip()
    year=request.args.get('year','').strip()
    case_id=request.args.get('case_id','').strip()
    effect_id=request.args.get('effect_id','').strip()
    linked_case_id=None
    effect_data=None
    report_type=request.args.get('report_type','completo')
    if report_type not in {'completo','ejecutivo','tecnico'}:
        abort(400)
    sql='SELECT * FROM cases WHERE user_id=?'
    args=[session['user_id']]
    if case_id:
        try:
            parsed_case_id=int(case_id)
        except ValueError:
            abort(400)
        linked_case_id=parsed_case_id
        sql+=' AND id=?'; args.append(parsed_case_id)
    if company:
        sql+=' AND company=?'; args.append(company)
    if year:
        try:
            parsed_year=int(year)
        except ValueError:
            abort(400)
        sql+=' AND tax_year=?'; args.append(parsed_year)
    sql+=' ORDER BY id'
    with db() as c:
        cases=c.execute(sql,args).fetchall()
        interest_sql='SELECT company,exercise_year,inputs,results,created_at FROM interest_calculations WHERE user_id=?'
        interest_args=[session['user_id']]
        if company:
            interest_sql+=' AND company=?'; interest_args.append(company)
        if year:
            interest_sql+=' AND exercise_year=?'; interest_args.append(int(year))
        interest_sql+=' ORDER BY id DESC'
        interest_records=c.execute(interest_sql,interest_args).fetchall()
        regime_records=c.execute('SELECT regime_name,jurisdiction,answers,result,created_at FROM regime_assessments WHERE user_id=? ORDER BY id DESC LIMIT 10',(session['user_id'],)).fetchall()
        if effect_id:
            try:
                effect_row=c.execute('SELECT company,exercise_year,results FROM tax_effect_calculations WHERE id=? AND user_id=?',(int(effect_id),session['user_id'])).fetchone()
            except ValueError:
                abort(400)
            if not effect_row:
                abort(404)
            effect_data=dict(effect_row)
            effect_data['results']=json.loads(effect_data['results'])
    if not cases and not effect_data and not interest_records:
        flash('No hay operaciones para los filtros seleccionados.','error')
        return redirect(url_for('informes'))
    try:
        from html import escape
        from reportlab.lib import colors
        from reportlab.lib.enums import TA_CENTER
        from reportlab.lib.pagesizes import A4
        from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
        from reportlab.lib.units import mm
        from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle
        from reportlab.graphics.shapes import Drawing
        from reportlab.graphics.charts.barcharts import VerticalBarChart
    except ImportError:
        flash('ReportLab no está instalado. Ejecuta pip install -r requirements.txt.','error')
        return redirect(url_for('informes'))
    out=io.BytesIO()
    doc=SimpleDocTemplate(out,pagesize=A4,rightMargin=17*mm,leftMargin=17*mm,topMargin=24*mm,bottomMargin=20*mm,title='Informe tributario Tribuanálisis')
    styles=getSampleStyleSheet()
    styles.add(ParagraphStyle(name='CoverTitle',parent=styles['Title'],textColor=colors.HexColor('#7A1E3C'),alignment=TA_CENTER,fontName='Helvetica-Bold',fontSize=19,leading=24,spaceAfter=12))
    styles.add(ParagraphStyle(name='BodySmall',parent=styles['BodyText'],fontSize=8,leading=11))
    report_title={'completo':'Informe completo','ejecutivo':'Resumen ejecutivo','tecnico':'Informe técnico'}.get(report_type,'Informe completo')
    scope=f"Empresa: {company or 'Todas'} · Ejercicio: {year or 'Todos'} · Operaciones incluidas: {len(cases)}"
    story=[Paragraph('TRIBUANÁLISIS · SEMANA 14',styles['CoverTitle']),Paragraph(escape(report_title),styles['Heading2']),Paragraph('Informe académico de operaciones sujetas a límites, restricciones o reglas especiales.',styles['BodyText']),Spacer(1,5*mm),Paragraph('Datos generales',styles['Heading2']),Paragraph(escape(scope),styles['BodyText']),Paragraph('Objetivo y metodología',styles['Heading2']),Paragraph('Identificar operaciones que requieren evaluación tributaria especial a partir de los datos aportados, consultar la clasificación preliminar y señalar las normas y documentos que deben verificarse. La revisión no sustituye el análisis del hecho económico ni la legislación vigente para el ejercicio.',styles['BodyText']),Paragraph('Alcance y advertencia',styles['Heading2']),Paragraph('La clasificación es preliminar. No constituye opinión legal ni determina un impuesto definitivo. Deben verificarse la vigencia normativa, los hechos, excepciones y documentos.',styles['BodyText']),Spacer(1,5*mm)]
    if cases:
        counts={}
        for item in cases:
            counts[item['category']]=counts.get(item['category'],0)+1
        top_categories=sorted(counts.items(),key=lambda entry:entry[1],reverse=True)[:6]
        drawing=Drawing(172*mm,48*mm)
        chart=VerticalBarChart()
        chart.x=12
        chart.y=8
        chart.width=154*mm
        chart.height=36*mm
        chart.data=[ [count for _,count in top_categories] ]
        chart.categoryAxis.categoryNames=[name[:18] for name,_ in top_categories]
        chart.categoryAxis.labels.fontSize=6
        chart.valueAxis.labels.fontSize=7
        chart.valueAxis.valueMin=0
        chart.valueAxis.valueMax=max(count for _,count in top_categories)+1
        chart.valueAxis.valueStep=1
        chart.bars[0].fillColor=colors.HexColor('#B85B72')
        drawing.add(chart)
        story.extend([Paragraph('Clasificación de operaciones',styles['Heading2']),drawing,Spacer(1,4*mm)])
    story.append(Paragraph('Operaciones incluidas',styles['Heading2']))
    table_data=[[Paragraph('<b>'+label+'</b>',styles['BodySmall']) for label in ['Código','Empresa','Operación','Jurisdicción','Ejercicio','Importe','Clasificación','Revisión']]]
    for item in cases:
        table_data.append([Paragraph(escape(str(value)),styles['BodySmall']) for value in [item['code'],item['company'],item['operation_type'] or item['category'],item['supplier_country'] or '—',str(item['tax_year'] or '—'),f"{item['currency'] or 'PEN'} {format_money(item['amount'])}",item['category'],f"{item['currency'] or 'PEN'} {format_money(item['review_amount'] or 0)}"]])
    if len(table_data)==1:
        table_data.append([Paragraph('No hay operaciones incluidas en los filtros.',styles['BodySmall'])]+['']*7)
    table=Table(table_data,repeatRows=1,colWidths=[17*mm,22*mm,25*mm,22*mm,12*mm,22*mm,32*mm,20*mm])
    table.setStyle(TableStyle([('BACKGROUND',(0,0),(-1,0),colors.HexColor('#7A1E3C')),('TEXTCOLOR',(0,0),(-1,0),colors.white),('FONTNAME',(0,0),(-1,0),'Helvetica-Bold'),('FONTSIZE',(0,0),(-1,-1),6.5),('LEADING',(0,0),(-1,-1),8),('GRID',(0,0),(-1,-1),.3,colors.HexColor('#DCCFD2')),('VALIGN',(0,0),(-1,-1),'TOP'),('ROWBACKGROUNDS',(0,1),(-1,-1),[colors.white,colors.HexColor('#FAF2F4')]),('LEFTPADDING',(0,0),(-1,-1),4),('RIGHTPADDING',(0,0),(-1,-1),4),('TOPPADDING',(0,0),(-1,-1),5),('BOTTOMPADDING',(0,0),(-1,-1),5)]))
    story.extend([table,Spacer(1,5*mm)])
    for item in cases:
        story.extend([Paragraph(escape(f"Diagnóstico {item['code']} · {item['category']}"),styles['Heading3']),Paragraph(escape(item['classification_reason'] or 'Sin explicación registrada.'),styles['BodySmall']),Paragraph(escape(f"Proveedor: {item['supplier_name'] or 'No consignado'} · Jurisdicción: {item['supplier_country'] or 'No informada'} · Revisión: {item['currency'] or 'PEN'} {format_money(item['review_amount'] or 0)} · Adición registrada: {item['currency'] or 'PEN'} {format_money(item['repair'] or 0)}"),styles['BodySmall'])])
        if item['rule_refs']:
            story.append(Paragraph(escape('Referencias a revisar: '+item['rule_refs']),styles['BodySmall']))
        story.append(Spacer(1,3*mm))
    story.append(Paragraph('Análisis de jurisdicciones y regímenes preferenciales',styles['Heading2']))
    story.append(Paragraph('La inclusión en el Anexo 1 activa una revisión, pero no determina por sí sola el tratamiento de la operación. Las evaluaciones de regímenes y sus criterios son indicios declarados por el usuario y requieren validación legal.',styles['BodySmall']))
    if regime_records:
        for regime in regime_records:
            story.append(Paragraph(escape(f"Régimen: {regime['regime_name']} · Jurisdicción: {regime['jurisdiction'] or 'No informada'} · {regime['created_at'][:10]}"),styles['BodySmall']))
            story.append(Paragraph(escape(regime['result']),styles['BodySmall']))
    if interest_records:
        story.extend([Spacer(1,4*mm),Paragraph('Intereses y EBITDA tributario',styles['Heading2'])])
        for record in interest_records:
            stored_inputs,values=restore_interest_record(
                json.loads(record['inputs']),json.loads(record['results']),record['exercise_year'],
            )
            title=Paragraph(escape(f"{record['company']} · Ejercicio {record['exercise_year']}"),styles['Heading3'])
            interest_table=[[Paragraph('<b>'+label+'</b>',styles['BodySmall']) for label in ['Concepto','Fórmula / datos ingresados','Resultado (S/)']]]
            interest_rows=[
                ('Renta neta luego de pérdidas','Renta neta anterior − pérdidas aplicadas',values['prior_tax_base']),
                ('Interés neto computable anterior','Gastos − ingresos gravados − intereses no deducidos',values['prior_interest_computable']),
                ('EBITDA tributario anterior','Renta neta luego de pérdidas + interés neto computable + depreciación + amortización',values['ebitda']),
                ('Límite referencial','EBITDA anterior × 30%',values['limit']),
                ('Gastos por intereses del ejercicio','Dato ingresado',values['current_interest_expense']),
                ('Ingresos por intereses gravados','Dato ingresado',values['current_interest_income']),
                ('Interés neto corriente','Gastos − ingresos gravados; si es negativo, se considera cero',values['current_net_interest']),
                ('Intereses asociados a una excepción especial','Importe informado, sujeto a validar el supuesto',values['special_interest_amount']),
                ('Intereses deducibles corrientes','Importe corriente asignado después del límite y ajuste',values['allowed_current']),
                ('Arrastre utilizado (FIFO)','Importe aplicado del ejercicio de origen más antiguo',values['allowed_carry']),
                ('Estimación bajo límite ordinario','Importe permitido menos ajuste por ingresos exonerados/inafectos',values['deductible_total']),
                ('Exceso corriente no deducido','Interés neto corriente − importe corriente asignado',values['excess_current']),
                ('Arrastre utilizado / pendiente','Aplicación por antigüedad (FIFO)',values['allowed_carry']),
                ('Arrastre vigente pendiente','Saldo dentro del plazo legal informado',values['carry_remaining']),
                ('Arrastre vencido excluido','Origen anterior a los cuatro ejercicios inmediatos siguientes',values['expired_carry']),
                ('Ingresos exonerados/inafectos totales','Dato ingresado',values['current_exempt_interest_income']),
                ('Importe excluido de esos ingresos','Dato ingresado conforme a la exclusión del art. 37(a)(3)',values['excluded_exempt_interest_income']),
                ('Ajuste por intereses exonerados/inafectos','Total ingresado menos importes excluidos conforme al art. 37(a)(3)',values['exempt_interest_offset']),
            ]
            for label,formula,amount in interest_rows:
                interest_table.append([Paragraph(escape(label),styles['BodySmall']),Paragraph(escape(formula),styles['BodySmall']),Paragraph(format_money(amount),styles['BodySmall'])])
            for lot in values.get('carry_lots',[]):
                interest_table.append([
                    Paragraph(escape(f"Arrastre {lot['source_year']} (vence {lot['expiry_year']})"),styles['BodySmall']),
                    Paragraph(escape(f"{format_money(lot['amount'])} − {format_money(lot['used'])} utilizado"),styles['BodySmall']),
                    Paragraph(format_money(lot['remaining']),styles['BodySmall']),
                ])
            interest_summary=Table(interest_table,repeatRows=1,colWidths=[42*mm,103*mm,30*mm])
            interest_summary.setStyle(TableStyle([('BACKGROUND',(0,0),(-1,0),colors.HexColor('#7A1E3C')),('TEXTCOLOR',(0,0),(-1,0),colors.white),('GRID',(0,0),(-1,-1),.3,colors.HexColor('#DCCFD2')),('FONTSIZE',(0,0),(-1,-1),6.5),('VALIGN',(0,0),(-1,-1),'TOP'),('LEFTPADDING',(0,0),(-1,-1),4),('RIGHTPADDING',(0,0),(-1,-1),4)]))
            exception_description=values.get('exception_status','Sin excepción declarada.')
            exception_detail=stored_inputs.get('exception_detail','')
            story.extend([title,interest_summary,Paragraph(escape('Excepción evaluada: '+exception_description),styles['BodySmall'])])
            if values.get('exception_type')=='qualified_bonds':
                bond_check=values['qualified_bond_check']
                bond_text=(
                    f"Condiciones declaradas: oferta pública primaria {bond_check['primary_offer']}; "
                    f"valores nominativos {bond_check['nominative']}; "
                    f"inversionistas no vinculados {bond_check['unrelated_investors']}."
                )
                story.append(Paragraph(escape(bond_text),styles['BodySmall']))
            if exception_detail:
                story.append(Paragraph(escape('Evidencia / detalle declarado: '+exception_detail),styles['BodySmall']))
            story.append(Paragraph(escape(values['status']),styles['BodySmall']))
        story.append(Paragraph('El importe es preliminar y se reproduce desde el cálculo guardado. Los arrastres, excepciones, causalidad, devengo, ingresos exonerados/inafectos y documentación deben validarse para el ejercicio.',styles['BodySmall']))
    story.extend([Paragraph('Base normativa y verificación',styles['Heading2']),Paragraph('LIR: artículos 37, 44, 32 y 32-A, según corresponda. Reglamento de la LIR: artículos 21, 86 y 87 y Anexo 1. Verifica las fuentes oficiales de SUNAT y el ejercicio gravable antes de adoptar una conclusión.',styles['BodySmall']),Paragraph('Conclusiones y recomendaciones',styles['Heading2']),Paragraph('El resultado describe alertas y datos pendientes; no afirma deducibilidad definitiva ni determina una adición sin confirmar el supuesto legal. Completa la evidencia, valida las excepciones y conserva el soporte del ejercicio antes de cerrar el análisis.',styles['BodySmall']),Paragraph('Anexos documentales: consulta y descarga los documentos asociados a cada operación desde el expediente autenticado.',styles['BodySmall']),Paragraph('Generado el '+datetime.now().strftime('%d/%m/%Y %H:%M'),styles['BodySmall'])])
    if effect_data:
        effect=effect_data['results']
        story.extend([Spacer(1,5*mm),Paragraph('Efecto tributario estimado',styles['Heading2']),Paragraph(escape(f"Empresa: {effect_data['company']} · Ejercicio: {effect_data['exercise_year']}"),styles['BodySmall']),Paragraph(escape(f"Adiciones: {format_money(effect['additions'])} · Deducciones: {format_money(effect['deductions'])} · Renta neta imponible estimada: {format_money(effect['taxable_income'])} · Impuesto estimado: {format_money(effect['estimated_tax'])} · Diferencia estimada: {format_money(effect['tax_difference'])}"),styles['BodySmall']),Paragraph('Estimación aritmética basada en los datos y la tasa ingresada por el usuario; no representa una liquidación definitiva.',styles['BodySmall'])])
    def page_footer(canvas,document):
        canvas.saveState()
        canvas.setFillColor(colors.HexColor('#7A1E3C'))
        canvas.rect(0,A4[1]-12*mm,A4[0],12*mm,fill=1,stroke=0)
        canvas.setFillColor(colors.white)
        canvas.setFont('Helvetica-Bold',8)
        canvas.drawString(17*mm,A4[1]-8*mm,'TRIBUANÁLISIS · TRIBUTACIÓN II')
        canvas.setFillColor(colors.HexColor('#786F73'))
        canvas.setFont('Helvetica',8)
        canvas.drawRightString(A4[0]-17*mm,10*mm,f'Página {document.page}')
        canvas.restoreState()
    doc.build(story,onFirstPage=page_footer,onLaterPages=page_footer)
    out.seek(0)
    filename='informe_'+uuid.uuid4().hex+'.pdf'
    REPORT_DIR.mkdir(parents=True,exist_ok=True)
    report_path=REPORT_DIR/filename
    report_path.write_bytes(out.getvalue())
    report_company=company or (cases[0]['company'] if len(cases)==1 else None)
    report_operation=(cases[0]['operation_type'] or cases[0]['category']) if len(cases)==1 else None
    report_year=int(year) if year else (cases[0]['tax_year'] if len(cases)==1 else None)
    with db() as c:
        report=c.execute(
            'INSERT INTO reports(user_id,case_id,filename,created_at,company,operation_type,exercise_year,report_type,cases_count) VALUES(?,?,?,?,?,?,?,?,?)',
            (session['user_id'],linked_case_id,filename,datetime.now().isoformat(timespec='seconds'),report_company,report_operation,report_year,report_type,len(cases)),
        )
        c.execute('UPDATE reports SET report_code=? WHERE id=?',(f'INF-{report.lastrowid:03d}',report.lastrowid))
    return send_file(report_path,mimetype='application/pdf',as_attachment=True,download_name='informe_tribuanalisis.pdf')

@app.route('/informes/guardado/<int:report_id>')
@login_required
def descargar_informe_guardado(report_id):
    with db() as c:
        report=c.execute('SELECT filename FROM reports WHERE id=? AND user_id=?',(report_id,session['user_id'])).fetchone()
    if not report or Path(report['filename']).name!=report['filename']:
        abort(404)
    return send_from_directory(REPORT_DIR,report['filename'],as_attachment=request.args.get('preview')!='1',download_name='informe_tribuanalisis.pdf')

@app.route('/backup')
@login_required
def descargar_respaldo():
    output=io.BytesIO()
    with tempfile.TemporaryDirectory() as temp_dir:
        snapshot=Path(temp_dir)/'database.db'
        source=sqlite3.connect(DB)
        destination=sqlite3.connect(snapshot)
        try:
            source.backup(destination)
        finally:
            destination.close()
            source.close()
        with zipfile.ZipFile(output,'w',compression=zipfile.ZIP_DEFLATED) as archive:
            archive.write(snapshot,arcname='database.db')
            for folder,archive_root in ((UPLOAD,'instance/uploads'),(REPORT_DIR,'reports')):
                if folder.exists():
                    for item in folder.rglob('*'):
                        if item.is_file() and not item.is_symlink():
                            archive.write(item,arcname=str(Path(archive_root)/item.relative_to(folder)))
    output.seek(0)
    return send_file(output,mimetype='application/zip',as_attachment=True,download_name='respaldo_tribuanalisis.zip')

@app.route('/equipo')
@login_required
def equipo(): return redirect(url_for('perfil'))

@app.route('/perfil',methods=['GET','POST'])
@login_required
def perfil():
    if request.method=='POST':
        name=request.form.get('name','').strip()
        if name:
            with db() as c: c.execute('UPDATE users SET name=? WHERE id=?',(name,session['user_id']))
            flash('Perfil actualizado.','success'); return redirect(url_for('perfil'))
    return render_template('profile.html')

@app.route('/informes')
@login_required
def informes():
    q=request.args.get('q','').strip()
    try:
        page=int(request.args.get('page','1'))
        if page<1:
            abort(400)
    except ValueError:
        abort(400)
    per_page=5
    report_filter=''
    report_args=[session['user_id']]
    if q:
        report_filter=" AND (COALESCE(reports.report_code,'') LIKE ? OR COALESCE(reports.company,cases.company,'') LIKE ? OR COALESCE(reports.operation_type,cases.operation_type,cases.category,'') LIKE ?)"
        report_args.extend([f'%{q}%']*3)
    with db() as c:
        report_join=' FROM reports LEFT JOIN cases ON reports.case_id=cases.id AND reports.user_id=cases.user_id WHERE reports.user_id=?'+report_filter
        total_reports=c.execute('SELECT COUNT(*)'+report_join,report_args).fetchone()[0]
        page_count=(total_reports+per_page-1)//per_page
        if page_count and page>page_count:
            abort(404)
        saved_reports=c.execute(
            'SELECT reports.id,reports.case_id,reports.report_code,reports.company,reports.operation_type,reports.exercise_year,reports.report_type,reports.cases_count,reports.created_at,cases.code AS case_code,cases.company AS case_company,cases.operation_type AS case_operation,cases.category AS case_category'+report_join+' ORDER BY reports.id DESC LIMIT ? OFFSET ?',
            report_args+[per_page,(page-1)*per_page],
        ).fetchall()
        effect_row=None
        effect_id=request.args.get('effect_id','').strip()
        if effect_id:
            try:
                effect_row=c.execute('SELECT id,company,exercise_year,results,created_at FROM tax_effect_calculations WHERE id=? AND user_id=?',(int(effect_id),session['user_id'])).fetchone()
            except ValueError:
                abort(400)
    effect=dict(effect_row) if effect_row else None
    if effect:
        effect['results']=json.loads(effect['results'])
    window_start=max(1,page-2)
    window_end=min(page_count,page+2)
    return render_template(
        'reports.html',saved_reports=saved_reports,effect=effect,q=q,page=page,
        page_count=page_count,page_numbers=range(window_start,window_end+1),
        total_reports=total_reports,range_start=(page-1)*per_page+1 if total_reports else 0,
        range_end=min(page*per_page,total_reports),
    )

@app.route('/plantillas/informe.docx')
@login_required
def descargar_plantilla_informe():
    return send_from_directory(
        Path(__file__).resolve().parent/'static'/'templates',
        'Plantilla_Informe_Tributario_TRIBUANALISIS.docx',
        as_attachment=True,
        download_name='Plantilla_Informe_Tributario_TRIBUANALISIS.docx',
    )

@app.post('/informes/efecto')
@login_required
def calcular_efecto_tributario():
    f=request.form
    try:
        company=f.get('company','').strip()
        year=int(f.get('exercise_year',''))
        accounting=float(f.get('accounting_result') or 0)
        additions=float(f.get('additions') or 0)
        deductions=float(f.get('deductions') or 0)
        losses=float(f.get('losses') or 0)
        rate=float(f.get('tax_rate') or 0)
        if (not company or year<2000 or year>datetime.now().year+1
                or any(not isfinite(value) for value in [accounting,additions,deductions,losses,rate])
                or min(additions,deductions,losses)<0 or not 0<=rate<=100):
            raise ValueError
    except (ValueError,TypeError):
        flash('Revisa la empresa, el ejercicio, los importes y la tasa ingresada.','error')
        return redirect(url_for('informes'))
    taxable=max(accounting+additions-deductions-losses,0)
    baseline=max(accounting-deductions-losses,0)
    results={'additions':additions,'deductions':deductions,'taxable_income':taxable,'estimated_tax':taxable*rate/100,'baseline_tax':baseline*rate/100,'tax_difference':(taxable-baseline)*rate/100}
    inputs={'accounting_result':accounting,'additions':additions,'deductions':deductions,'losses':losses,'tax_rate':rate}
    with db() as c:
        cur=c.execute('INSERT INTO tax_effect_calculations(user_id,company,exercise_year,inputs,results,created_at) VALUES(?,?,?,?,?,?)',(session['user_id'],company,year,json.dumps(inputs),json.dumps(results),datetime.now().isoformat(timespec='seconds')))
        effect_id=cur.lastrowid
    flash('Efecto tributario estimado y guardado. Confirma la tasa aplicable y las reglas particulares antes de usarlo.','success')
    return redirect(url_for('informes',effect_id=effect_id))

@app.route('/informe/<int:case_id>.csv')
@login_required
def informe_csv(case_id):
    case=owned_case(case_id)
    if not case: abort(404)
    output=io.StringIO(); w=csv.writer(output); w.writerow(['Código','Empresa','Categoría','Importe','Aceptado','Reparo','Estado']); w.writerow([case['code'],case['company'],case['category'],case['amount'],case['accepted'],case['repair'],case['status']])
    mem=io.BytesIO(output.getvalue().encode('utf-8-sig')); mem.seek(0)
    return send_file(mem,mimetype='text/csv',as_attachment=True,download_name=f"informe_{case['code']}.csv")

@app.route('/plantillas/comprobante.jpg')
@login_required
def ejemplo_jpg():
    return send_file(BASE/'static'/'samples'/'ejemplo_documento.jpg',mimetype='image/jpeg',as_attachment=True,download_name='ejemplo_documento_demostrativo.jpg')

@app.route('/plantillas/comprobante.pdf')
@login_required
def ejemplo_pdf():
    try:
        from reportlab.lib.pagesizes import A4
        from reportlab.pdfgen import canvas
        from reportlab.lib import colors
        out=io.BytesIO(); pdf=canvas.Canvas(out,pagesize=A4); width,height=A4
        pdf.setFillColor(colors.HexColor('#7A1E3C')); pdf.rect(0,height-115,width,115,fill=1,stroke=0)
        pdf.setFillColor(colors.white); pdf.setFont('Helvetica-Bold',18); pdf.drawString(48,height-62,'DOCUMENTO DEMOSTRATIVO')
        pdf.setFont('Helvetica',10); pdf.drawString(48,height-84,'TRIBUANALISIS SEM 14 · MATERIAL FICTICIO PARA PRUEBAS')
        pdf.setFillColor(colors.HexColor('#17334B')); pdf.setFont('Helvetica-Bold',13); pdf.drawString(48,height-155,'Ejemplo de sustento de una operación')
        pdf.setFont('Helvetica',10); pdf.drawString(48,height-180,'Empresa: Comercial Ejemplo S.A.C.')
        pdf.drawString(48,height-198,'Descripción: Servicio de publicidad digital para promocionar productos.')
        pdf.drawString(48,height-216,'Importe referencial: S/ 850.00')
        pdf.setFillColor(colors.HexColor('#B85B72')); pdf.rect(48,height-290,width-96,38,fill=1,stroke=0)
        pdf.setFillColor(colors.white); pdf.setFont('Helvetica-Bold',11); pdf.drawString(60,height-267,'NO ES COMPROBANTE DE PAGO NI TIENE VALIDEZ TRIBUTARIA')
        pdf.setFillColor(colors.HexColor('#817982')); pdf.setFont('Helvetica',9); pdf.drawString(48,90,'Archivo creado exclusivamente para probar la carga de documentos en la plataforma.')
        pdf.save(); out.seek(0)
        return send_file(out,mimetype='application/pdf',as_attachment=True,download_name='ejemplo_documento_demostrativo.pdf')
    except ImportError:
        flash('ReportLab no está instalado. Ejecuta pip install -r requirements.txt.','error')
        return redirect(url_for('importaciones'))

@app.route('/plantillas/casos.csv')
@login_required
def plantilla_csv():
    data='empresa,ruc,fecha,importe,tipo_operacion,descripcion,relacionado_negocio,comprobante,medio_pago\nComercial Ejemplo SAC,20123456789,2026-01-15,850,Publicidad,Servicio de publicidad digital para promocionar productos,si,si,transferencia\nComercial Ejemplo SAC,20123456789,2026-01-20,320,Representación,Atención a clientes y proveedores,si,si,tarjeta\n'
    return send_file(io.BytesIO(data.encode('utf-8-sig')),mimetype='text/csv',as_attachment=True,download_name='plantilla_casos_tribuanalisis.csv')

@app.route('/plantillas/casos.xlsx')
@login_required
def plantilla_xlsx():
    try:
        from openpyxl import Workbook
        wb=Workbook(); ws=wb.active; ws.title='Operaciones'
        ws.append(['empresa','ruc','fecha','importe','tipo_operacion','descripcion','relacionado_negocio','comprobante','medio_pago'])
        ws.append(['Comercial Ejemplo SAC','20123456789','2026-01-15',850,'Publicidad','Servicio de publicidad digital para promocionar productos','si','si','transferencia'])
        ws.append(['Comercial Ejemplo SAC','20123456789','2026-01-20',320,'Representación','Atención a clientes y proveedores','si','si','tarjeta'])
        ws.append(['SERVICIO DEMOSTRATIVO','', '2026-01-22',150,'Gasto personal','Compra de uso personal no vinculado al negocio','no','no','efectivo'])
        out=io.BytesIO(); wb.save(out); out.seek(0)
        return send_file(out,mimetype='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',as_attachment=True,download_name='plantilla_casos_tribuanalisis.xlsx')
    except ImportError:
        flash('Instala openpyxl para descargar la plantilla Excel.','error'); return redirect(url_for('importaciones'))

@app.route('/api/stats')
@login_required
def api_stats():
    with db() as c:
        row=c.execute('SELECT COUNT(*) total,COALESCE(SUM(repair),0) repairs FROM cases WHERE user_id=?',(session['user_id'],)).fetchone()
    return jsonify(dict(row))

@app.errorhandler(413)
def too_large(e): flash('El archivo supera el límite de 20 MB.','error'); return redirect(url_for('importaciones'))

init_db()

if __name__=='__main__':
    url = 'http://127.0.0.1:5000'
    print(f'TRIBUANALISIS SEM 14 disponible en {url}')
    # Abre el navegador predeterminado de Windows (Edge si está configurado como predeterminado).
    threading.Timer(1.2, lambda: webbrowser.open(url, new=2)).start()
    app.run(host='127.0.0.1', port=5000, debug=False)
