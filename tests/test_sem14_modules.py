import base64
import json
import os
import re
import sqlite3
import subprocess
import sys
import tempfile
import unittest
import zipfile
import zlib
from io import BytesIO
from pathlib import Path
from xml.etree import ElementTree

_TEST_BOOTSTRAP_STORAGE=tempfile.TemporaryDirectory()
unittest.addModuleCleanup(_TEST_BOOTSTRAP_STORAGE.cleanup)
_storage_environment={
    key:os.environ.get(key)
    for key in ('RENDER_DISK_PATH','DATABASE_PATH','UPLOAD_DIR','REPORTS_DIR','SECRET_KEY')
}
os.environ['RENDER_DISK_PATH']=_TEST_BOOTSTRAP_STORAGE.name
os.environ['DATABASE_PATH']=str(Path(_TEST_BOOTSTRAP_STORAGE.name)/'database.db')
os.environ['UPLOAD_DIR']=str(Path(_TEST_BOOTSTRAP_STORAGE.name)/'uploads')
os.environ['REPORTS_DIR']=str(Path(_TEST_BOOTSTRAP_STORAGE.name)/'reports')
os.environ['SECRET_KEY']='test-bootstrap-secret'
import app as application
for _key,_value in _storage_environment.items():
    if _value is None:
        os.environ.pop(_key,None)
    else:
        os.environ[_key]=_value


class Sem14ModuleTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.root = Path(self.temporary.name)
        self.original_paths = (application.BASE, application.DB, application.UPLOAD, application.REPORT_DIR)
        application.BASE = self.root
        application.DB = self.root / 'database.db'
        self.test_database = application.DB
        application.UPLOAD = self.root / 'instance' / 'uploads'
        application.REPORT_DIR = self.root / 'reports'
        application.app.config.update(TESTING=True, SECRET_KEY='test-only')
        application.init_db()
        self.client = application.app.test_client()
        self.client.post('/register', data={
            'name': 'Test User',
            'email': 'test@example.com',
            'password': 'secret123',
            'confirm': 'secret123',
        })
        self.client.post('/login', data={'email': 'test@example.com', 'password': 'secret123'})

    def query(self, statement, parameters=()):
        connection = sqlite3.connect(application.DB)
        try:
            return connection.execute(statement, parameters).fetchall()
        finally:
            connection.close()

    def extract_pdf_stream_text(self, pdf_data):
        decoded=[]
        for match in re.finditer(rb'stream\r?\n',pdf_data):
            end=pdf_data.find(b'endstream',match.end())
            if end<0:
                continue
            stream=pdf_data[match.end():end].rstrip(b'\r\n')
            try:
                decoded.append(zlib.decompress(stream))
                continue
            except zlib.error:
                pass
            try:
                ascii85=stream.split(b'~>',1)[0]
                decoded.append(zlib.decompress(base64.a85decode(ascii85)))
            except (ValueError,zlib.error):
                decoded.append(stream)
        return b'\n'.join(decoded)

    def tearDown(self):
        application.BASE, application.DB, application.UPLOAD, application.REPORT_DIR = self.original_paths
        application.app.config.update(TESTING=False)
        self.temporary.cleanup()

    def test_ebitda_form_renders_generated_banner_and_calculation_fields(self):
        response = self.client.get('/intereses-ebitda')
        self.assertEqual(response.status_code, 200)
        self.assertIn(b'interest-ebitda-hero.png', response.data)
        self.assertIn(b'Regla de referencia', response.data)
        self.assertIn(b'exception_type', response.data)
        self.assertIn(b'type="text" inputmode="decimal"', response.data)
        self.assertNotIn(b'name="current_interest_expense" required value="0"', response.data)
        self.assertIn(b"event.preventDefault();", response.data)
        self.assertIn(b"fetch(form.action", response.data)
        for field in ('company', 'exercise_year', 'prior_taxable_income', 'current_interest_expense', 'carried_interest[]', 'carry_year[]'):
            self.assertIn(f'name="{field}"'.encode(), response.data)
        asset_response = self.client.get('/static/images/interest-ebitda-hero.png')
        self.assertEqual(asset_response.status_code, 200)
        self.assertTrue(asset_response.data.startswith(b'\x89PNG\r\n\x1a\n'))
        asset_response.close()

    def test_interest_validation_preserves_form_values_without_saving_invalid_data(self):
        response=self.client.post('/intereses-ebitda',data={
            'company':'Empresa que persiste S.A.C.','exercise_year':'2026',
            'prior_taxable_income':'1.234,56','prior_losses':'0',
            'prior_interest_expense':'importe inválido','prior_interest_income':'0',
            'prior_interest_nondeductible':'0','prior_depreciation':'0',
            'prior_amortization':'0','current_interest_expense':'0',
            'current_interest_income':'0','current_exempt_interest_income':'0',
            'excluded_exempt_interest_income':'0','carried_interest[]':'',
            'carry_year[]':'','exception_type':'none',
        })
        self.assertEqual(response.status_code,200)
        self.assertIn(b'value="Empresa que persiste S.A.C."',response.data)
        self.assertIn(b'name="exercise_year" min="2021" max="2100" value="2026"',response.data)
        self.assertIn(b'value="1.234,56"',response.data)
        self.assertIn('Importe inválido.'.encode(),response.data)
        self.assertEqual(self.query('SELECT COUNT(*) FROM interest_calculations')[0][0],0)

    def add_case(self, **overrides):
        data = {
            'company': 'Empresa de prueba S.A.C.',
            'ruc': '20123456789',
            'tax_year': '2026',
            'operation_date': '2026-03-15',
            'amount': '100',
            'currency': 'PEN',
            'operation_type': 'Servicios del exterior',
            'description': 'Servicio documentado para la actividad empresarial.',
            'supplier_name': 'Proveedor de prueba',
            'supplier_country': 'Anguila',
            'supplier_address': 'Dirección de prueba',
            'supplier_type': 'No domiciliado',
            'related_party': 'no',
            'intermediary': 'no',
            'preferential_regime': 'desconocido',
            'regime_known': 'desconocido',
            'business_related': 'si',
            'has_receipt': 'si',
            'payment_method': 'Transferencia',
        }
        data.update(overrides)
        return self.client.post('/nuevo-analisis', data=data, follow_redirects=True)

    def test_seeded_annex_and_foreign_country_does_not_auto_reject(self):
        count = self.query('SELECT COUNT(*) FROM jurisdictions WHERE is_annex1=1')[0][0]
        self.assertEqual(count, 44)
        response = self.add_case()
        self.assertEqual(response.status_code, 200)
        row = self.query('SELECT category,review_amount,rule_refs FROM cases')[0]
        self.assertNotIn('no deducible', row[0].lower())
        self.assertEqual(row[1], 100)
        self.assertIn('art. 44', row[2])

    def test_case_is_marked_analyzed_only_with_complete_support_and_no_pending_rules(self):
        complete_case={
            'company':'Caso con sustento completo S.A.C.','tax_year':'2026',
            'amount':'100','currency':'PEN','operation_type':'Servicios administrativos',
            'description':'Servicio de soporte administrativo para la operación ordinaria.',
            'business_related':'si','has_receipt':'si','payment_method':'Transferencia',
            'related_party':'no','preferential_regime':'no','regime_known':'si','supplier_country':'',
        }
        response=self.client.post('/nuevo-analisis',data=complete_case,follow_redirects=True)
        self.assertEqual(response.status_code,200)
        analyzed=self.query('SELECT status,category,review_amount,rule_refs FROM cases WHERE company=?',('Caso con sustento completo S.A.C.',))[0]
        self.assertEqual(analyzed[0],'Analizado')
        self.assertTrue(analyzed[1].startswith('Potencialmente deducible'))
        self.assertEqual(analyzed[2],0)
        self.assertEqual(analyzed[3],'')

        case_id=self.query('SELECT id FROM cases WHERE company=?',('Caso con sustento completo S.A.C.',))[0][0]
        connection=sqlite3.connect(application.DB)
        try:
            connection.execute('UPDATE cases SET status=? WHERE id=?',('En revisión',case_id))
            connection.commit()
        finally:
            connection.close()
        application.init_db()
        migrated_status=self.query('SELECT status FROM cases WHERE id=?',(case_id,))[0][0]
        self.assertEqual(migrated_status,'Analizado')

        response=self.client.post('/nuevo-analisis',data={
            **{**complete_case,'company':'Caso sin archivo S.A.C.'},
        },follow_redirects=True)
        self.assertEqual(response.status_code,200)
        no_attachment=self.query('SELECT status FROM cases WHERE company=?',('Caso sin archivo S.A.C.',))[0][0]
        self.assertEqual(no_attachment,'Analizado')

        response=self.client.post('/nuevo-analisis',data={
            **{**complete_case,'company':'Caso con pago en efectivo S.A.C.','payment_method':'Efectivo'},
        },follow_redirects=True)
        self.assertEqual(response.status_code,200)
        cash_payment=self.query('SELECT status FROM cases WHERE company=?',('Caso con pago en efectivo S.A.C.',))[0][0]
        self.assertEqual(cash_payment,'Analizado')

        response=self.client.post('/nuevo-analisis',data={
            **{**complete_case,'company':'Caso con intereses S.A.C.','operation_type':'Intereses y financiamiento','description':'Intereses de un préstamo empresarial.'},
        },follow_redirects=True)
        self.assertEqual(response.status_code,200)
        legal_review=self.query('SELECT status,category,rule_refs FROM cases WHERE company=?',('Caso con intereses S.A.C.',))[0]
        self.assertEqual(legal_review[0],'En revisión')
        self.assertNotEqual(legal_review[1],analyzed[1])
        self.assertIn('art. 37',legal_review[2].lower())

    def test_us_software_subscription_with_verified_ordinary_regime_is_analyzed(self):
        case={
            'company':'Comercial Andina S.A.C.','ruc':'20601234567',
            'tax_year':'2026','operation_date':'2026-04-20',
            'amount':'12000','currency':'PEN',
            'operation_type':'Servicios del exterior',
            'description':'Suscripción anual a una plataforma de gestión de inventarios y ventas utilizada por la empresa.',
            'supplier_name':'Cloud Systems Inc.','supplier_country':'Estados Unidos',
            'supplier_address':'350 Fifth Avenue, New York, Estados Unidos',
            'supplier_type':'No domiciliado','related_party':'no',
            'intermediary':'no','preferential_regime':'no','regime_known':'si',
            'business_related':'si','has_receipt':'si',
            'payment_method':'Transferencia',
        }
        response=self.client.post('/nuevo-analisis',data={
            **case,'document':(BytesIO(b'%PDF-1.7\nsupport'),'subscription-support.pdf'),
        },content_type='multipart/form-data',follow_redirects=True)
        self.assertEqual(response.status_code,200)
        saved=self.query(
            'SELECT status,category,review_amount,rule_refs FROM cases WHERE company=?',
            ('Comercial Andina S.A.C.',),
        )[0]
        self.assertEqual(saved[0],'Analizado')
        self.assertTrue(saved[1].startswith('Potencialmente deducible'))
        self.assertEqual(saved[2],0)
        self.assertEqual(saved[3],'')

        pending_case={**case,'company':'Cloud Regime Pending S.A.C.','regime_known':'desconocido'}
        response=self.client.post('/nuevo-analisis',data={
            **pending_case,'document':(BytesIO(b'%PDF-1.7\nsupport'),'pending-support.pdf'),
        },content_type='multipart/form-data',follow_redirects=True)
        self.assertEqual(response.status_code,200)
        pending=self.query(
            'SELECT status,category,rule_refs FROM cases WHERE company=?',
            ('Cloud Regime Pending S.A.C.',),
        )[0]
        self.assertEqual(pending[0],'En revisión')
        self.assertIn('Pendiente',pending[1])

    def test_imported_cases_are_analyzed_only_when_required_fields_are_complete(self):
        csv_content=(
            'empresa,tipo_operacion,descripcion,relacionado_negocio,comprobante,parte_vinculada\n'
            'Caso importado,Servicios administrativos,Servicio documentado para el negocio,si,si,no\n'
        ).encode('utf-8')
        response=self.client.post('/importaciones',data={
            'file':(BytesIO(csv_content),'casos.csv'),
        },content_type='multipart/form-data',follow_redirects=True)
        self.assertEqual(response.status_code,200)
        row=self.query('SELECT status,category,related_party FROM cases WHERE company=?',('Caso importado',))[0]
        self.assertEqual(row,('Analizado','Potencialmente deducible – verificar requisitos','no'))

    def test_history_filters_and_paginates_five_cases_per_page(self):
        for index in range(7):
            self.add_case(
                company=f'Historial Empresa {index}',
                operation_date=f'2026-03-{index+1:02d}',
            )
        rows = self.query('SELECT id,code FROM cases ORDER BY id DESC')
        connection = sqlite3.connect(application.DB)
        try:
            connection.execute('UPDATE cases SET status=? WHERE id=?', ('Analizado', rows[0][0]))
            connection.execute('UPDATE cases SET repair=? WHERE id=?', (25, rows[1][0]))
            connection.commit()
        finally:
            connection.close()

        first_page = self.client.get('/historial?q=Historial')
        self.assertEqual(first_page.status_code, 200)
        self.assertIn(b'history-analysis-hero.png', first_page.data)
        self.assertIn(b'Mostrando 1 \xe2\x80\x93 5 de 7 an\xc3\xa1lisis', first_page.data)
        self.assertIn(b'<b>7</b><span>An\xc3\xa1lisis registrados</span>', first_page.data)
        self.assertIn(rows[0][1].encode(), first_page.data)
        self.assertNotIn(rows[-1][1].encode(), first_page.data)
        self.assertIn(b'q=Historial', first_page.data)
        self.assertIn(b'page=2', first_page.data)

        second_page = self.client.get('/historial?q=Historial&page=2')
        self.assertEqual(second_page.status_code, 200)
        self.assertIn(rows[-1][1].encode(), second_page.data)
        self.assertIn(b'Mostrando 6 \xe2\x80\x93 7 de 7 an\xc3\xa1lisis', second_page.data)
        date_filter = self.client.get('/historial?q=Historial&analysis_date=2026-03-01')
        self.assertEqual(date_filter.status_code, 200)
        self.assertIn(b'Mostrando 1 \xe2\x80\x93 1 de 1 an\xc3\xa1lisis', date_filter.data)
        self.assertEqual(self.client.get('/historial?analysis_date=2026-13-40').status_code, 400)
        self.assertEqual(self.client.get('/historial?page=0').status_code, 400)
        illustration = self.client.get('/static/images/history-analysis-hero.png')
        self.assertEqual(illustration.status_code, 200)
        self.assertTrue(illustration.data.startswith(b'\x89PNG\r\n\x1a\n'))
        illustration.close()

    def test_interest_calculation_history_is_centralized_and_deletable_by_owner(self):
        response=self.client.post('/intereses-ebitda',data={
            'company':'Empresa de intereses S.A.C.','exercise_year':'2026',
            'prior_taxable_income':'1000','prior_losses':'0',
            'prior_interest_expense':'0','prior_interest_income':'0',
            'prior_interest_nondeductible':'0','prior_depreciation':'0','prior_amortization':'0',
            'current_interest_expense':'400','current_interest_income':'0',
            'current_exempt_interest_income':'0','excluded_exempt_interest_income':'0',
            'exception_type':'none',
        })
        self.assertEqual(response.status_code,200)
        self.assertIn(b'Ver historial guardado',response.data)
        self.assertNotIn(b'C\xc3\xa1lculos recientes',response.data)
        calculation_id=self.query('SELECT id FROM interest_calculations')[0][0]

        history=self.client.get('/historial?tab=intereses&interest_year=2026')
        self.assertEqual(history.status_code,200)
        self.assertIn(b'Intereses y EBITDA',history.data)
        self.assertIn(b'Empresa de intereses S.A.C.',history.data)
        self.assertIn(b'Abrir c\xc3\xa1lculo',history.data)
        self.assertIn(b'Eliminar c\xc3\xa1lculo',history.data)

        other_client=application.app.test_client()
        other_client.post('/register',data={
            'name':'Other User','email':'other@example.com',
            'password':'secret123','confirm':'secret123',
        })
        other_client.post('/login',data={
            'email':'other@example.com','password':'secret123',
        })
        denied=other_client.post(f'/intereses-ebitda/{calculation_id}/eliminar')
        self.assertEqual(denied.status_code,404)
        self.assertEqual(self.query('SELECT COUNT(*) FROM interest_calculations')[0][0],1)

        deleted=self.client.post(
            f'/intereses-ebitda/{calculation_id}/eliminar',
            data={'interest_year':'2026'},follow_redirects=True,
        )
        self.assertEqual(deleted.status_code,200)
        self.assertIn(b'C\xc3\xa1lculo de intereses y EBITDA eliminado.',deleted.data)
        self.assertEqual(self.query('SELECT COUNT(*) FROM interest_calculations')[0][0],0)
        self.assertEqual(self.client.get(f'/intereses-ebitda?calculation_id={calculation_id}').status_code,404)

    def test_render_disk_storage_survives_application_restart(self):
        render_disk=self.root/'persistent-render-disk'
        environment=os.environ.copy()
        environment['RENDER_DISK_PATH']=str(render_disk)
        environment['SECRET_KEY']='render-test-secret'
        for variable in ('DATABASE_PATH','UPLOAD_DIR','REPORTS_DIR'):
            environment.pop(variable,None)
        script=r'''
import os
import sqlite3
import sys
from pathlib import Path
import app

root=Path(os.environ['RENDER_DISK_PATH'])
assert app.DB==root/'database.db'
assert app.UPLOAD==root/'uploads'
assert app.REPORT_DIR==root/'reports'
assert app.app.secret_key=='render-test-secret'
if sys.argv[1]=='write':
    with app.db() as connection:
        user=connection.execute(
            'INSERT INTO users(name,email,password,created_at) VALUES(?,?,?,?)',
            ('Persistent User','persistent@example.com','hashed','2026-01-01'),
        )
        user_id=user.lastrowid
        case=connection.execute(
            'INSERT INTO cases(code,user_id,company,category,created_at) VALUES(?,?,?,?,?)',
            ('PERSIST-001',user_id,'Persistent Company','Test','2026-01-01'),
        )
        case_id=case.lastrowid
        connection.execute(
            'INSERT INTO attachments(user_id,case_id,filename,original_name,created_at) VALUES(?,?,?,?,?)',
            (user_id,case_id,'contract.pdf','contract.pdf','2026-01-01'),
        )
        connection.execute(
            'INSERT INTO reports(user_id,case_id,filename,created_at) VALUES(?,?,?,?)',
            (user_id,case_id,'report.pdf','2026-01-01'),
        )
    (app.UPLOAD/'contract.pdf').write_bytes(b'persisted attachment')
    (app.REPORT_DIR/'report.pdf').write_bytes(b'persisted report')
else:
    with app.db() as connection:
        assert connection.execute('SELECT 1 FROM users WHERE email=?',('persistent@example.com',)).fetchone()
        assert connection.execute('SELECT 1 FROM cases WHERE code=?',('PERSIST-001',)).fetchone()
        assert connection.execute('SELECT 1 FROM attachments WHERE filename=?',('contract.pdf',)).fetchone()
        assert connection.execute('SELECT 1 FROM reports WHERE filename=?',('report.pdf',)).fetchone()
    assert (app.UPLOAD/'contract.pdf').read_bytes()==b'persisted attachment'
    assert (app.REPORT_DIR/'report.pdf').read_bytes()==b'persisted report'
'''
        for phase in ('write','read'):
            completed=subprocess.run(
                [sys.executable,'-c',script,phase],
                cwd=str(Path(__file__).resolve().parents[1]),env=environment,
                capture_output=True,text=True,timeout=60,
            )
            self.assertEqual(completed.returncode,0,completed.stderr or completed.stdout)
        custom_database=self.root/'custom-storage'/'app.sqlite'
        custom_uploads=self.root/'custom-storage'/'documents'
        custom_reports=self.root/'custom-storage'/'pdfs'
        environment['DATABASE_PATH']=str(custom_database)
        environment['UPLOAD_DIR']=str(custom_uploads)
        environment['REPORTS_DIR']=str(custom_reports)
        custom_paths=subprocess.run(
            [
                sys.executable,'-c',
                'import app; from pathlib import Path; '
                f'assert app.DB==Path({str(custom_database)!r}); '
                f'assert app.UPLOAD==Path({str(custom_uploads)!r}); '
                f'assert app.REPORT_DIR==Path({str(custom_reports)!r})',
            ],
            cwd=str(Path(__file__).resolve().parents[1]),env=environment,
            capture_output=True,text=True,timeout=60,
        )
        self.assertEqual(custom_paths.returncode,0,custom_paths.stderr or custom_paths.stdout)

    def test_existing_database_and_uploads_are_migrated_without_losing_cases(self):
        legacy_database = self.root / 'legacy.db'
        legacy_upload = self.root / 'static' / 'uploads'
        legacy_upload.mkdir(parents=True)
        (legacy_upload / 'old_contract.pdf').write_bytes(b'%PDF-1.4 legacy')
        connection = sqlite3.connect(legacy_database)
        try:
            connection.execute('CREATE TABLE users(id INTEGER PRIMARY KEY,name TEXT NOT NULL,email TEXT UNIQUE NOT NULL,password TEXT NOT NULL,created_at TEXT NOT NULL)')
            connection.execute('INSERT INTO users VALUES(1,?,?,?,?)', ('Legacy User','legacy@example.com','hashed','2025-01-01'))
            connection.commit()
        finally:
            connection.close()
        # Create the earlier schema directly so init_db exercises its additive migrations.
        connection = sqlite3.connect(legacy_database)
        try:
            connection.execute('CREATE TABLE batches(id INTEGER PRIMARY KEY,batch_code TEXT NOT NULL,user_id INTEGER NOT NULL,filename TEXT NOT NULL,file_type TEXT NOT NULL,created_at TEXT NOT NULL)')
            connection.execute('CREATE TABLE cases(id INTEGER PRIMARY KEY,code TEXT NOT NULL,user_id INTEGER NOT NULL,batch_id INTEGER,company TEXT NOT NULL,ruc TEXT,category TEXT NOT NULL,description TEXT,amount REAL DEFAULT 0,accepted REAL DEFAULT 0,repair REAL DEFAULT 0,status TEXT DEFAULT "Pendiente",operation_date TEXT,created_at TEXT NOT NULL)')
            connection.execute('INSERT INTO cases(id,code,user_id,company,category,amount,created_at) VALUES(1,"OLD-1",1,"Empresa legada","En revisión",75,"2025-01-01")')
            connection.execute('CREATE TABLE attachments(id INTEGER PRIMARY KEY,user_id INTEGER NOT NULL,case_id INTEGER,batch_id INTEGER,filename TEXT NOT NULL,original_name TEXT NOT NULL,created_at TEXT NOT NULL)')
            connection.execute('INSERT INTO attachments VALUES(1,1,1,NULL,"old_contract.pdf","contrato.pdf","2025-01-01")')
            connection.commit()
        finally:
            connection.close()
        application.DB = legacy_database
        application.init_db()
        connection = sqlite3.connect(legacy_database)
        try:
            saved_case = connection.execute('SELECT company,amount FROM cases WHERE id=1').fetchone()
            migrated_columns = {row[1] for row in connection.execute('PRAGMA table_info(cases)')}
        finally:
            connection.close()
        self.assertEqual(saved_case, ('Empresa legada', 75))
        self.assertIn('supplier_country', migrated_columns)
        self.assertTrue((application.UPLOAD / 'old_contract.pdf').is_file())
        application.DB = self.test_database

    def test_interest_limit_and_expired_carry_are_recorded(self):
        response = self.client.post('/intereses-ebitda', data={
            'company': 'Empresa de prueba S.A.C.',
            'exercise_year': '2026',
            'prior_taxable_income': '1000',
            'prior_losses': '100',
            'prior_interest_expense': '80',
            'prior_interest_income': '20',
            'prior_interest_nondeductible': '10',
            'prior_depreciation': '50',
            'prior_amortization': '10',
            'current_interest_expense': '500',
            'current_interest_income': '100',
            'current_exempt_interest_income': '0',
            'excluded_exempt_interest_income': '0',
            'carried_interest': '50',
            'carry_year': '2021',
            'exception_confirmed': 'no',
        }, follow_redirects=True)
        self.assertEqual(response.status_code, 200)
        self.assertIn(b'303.00', response.data)
        stored = self.query('SELECT results FROM interest_calculations')[0][0]
        self.assertIn('"expired_carry": 50.0', stored)
        saved = json.loads(stored)
        self.assertEqual(saved['ebitda'], 1010.0)
        self.assertEqual(saved['current_interest_expense'], 500.0)
        self.assertEqual(saved['current_interest_income'], 100.0)
        self.assertEqual(saved['allowed_current'], 303.0)
        report = self.client.get('/informes/generar.pdf?company=Empresa%20de%20prueba%20S.A.C.&year=2026')
        self.assertEqual(report.status_code, 200)
        self.assertTrue(report.data.startswith(b'%PDF'))
        self.assertIn(b'303.00', self.extract_pdf_stream_text(report.data))
        report.close()
        saved_report = self.query('SELECT report_code,company,report_type,cases_count FROM reports')[0]
        self.assertEqual(saved_report, ('INF-001','Empresa de prueba S.A.C.','completo',0))

    def test_money_amounts_use_thousands_separators_in_results_and_pdf(self):
        response=self.client.post('/intereses-ebitda',data={
            'company':'Comercial Andina S.A.C.','exercise_year':'2026',
            'prior_taxable_income':'4,500,000.00','prior_losses':'0.00',
            'prior_interest_expense':'350,000.00','prior_interest_income':'0.00',
            'prior_interest_nondeductible':'0.00','prior_depreciation':'500,000.00',
            'prior_amortization':'200,000.00','current_interest_expense':'1,800,000.00',
            'current_interest_income':'900,000.00','current_exempt_interest_income':'0.00',
            'excluded_exempt_interest_income':'0.00','exception_type':'none',
        })
        self.assertEqual(response.status_code,200)
        self.assertIn(b'5,550,000.00',response.data)
        self.assertIn(b'1,665,000.00',response.data)
        self.assertIn(b'1,800,000.00',response.data)
        saved=json.loads(self.query('SELECT results FROM interest_calculations')[0][0])
        self.assertEqual(saved['ebitda'],5_550_000.0)
        self.assertEqual(saved['limit'],1_665_000.0)

        report=self.client.get('/informes/generar.pdf?company=Comercial%20Andina%20S.A.C.&year=2026')
        self.assertEqual(report.status_code,200)
        report_text=self.extract_pdf_stream_text(report.data)
        self.assertIn(b'5,550,000.00',report_text)
        self.assertIn(b'1,665,000.00',report_text)
        report.close()

    def test_interest_results_reopen_with_inputs_and_fifo_carry_lots(self):
        response = self.client.post('/intereses-ebitda', data={
            'company': 'Comercial Andina S.A.C.',
            'exercise_year': '2026',
            'prior_taxable_income': '1.000,00',
            'prior_losses': '100,00',
            'prior_interest_expense': '80,00',
            'prior_interest_income': '20,00',
            'prior_interest_nondeductible': '10,00',
            'prior_depreciation': '50,00',
            'prior_amortization': '10,00',
            'current_interest_expense': '500,00',
            'current_interest_income': '100,00',
            'current_exempt_interest_income': '0,00',
            'excluded_exempt_interest_income': '0,00',
            'carried_interest[]': ['50,00', '40,00'],
            'carry_year[]': ['2022', '2021'],
            'exception_type': 'none',
        }, follow_redirects=True)
        self.assertEqual(response.status_code, 200)
        stored = self.query('SELECT id,inputs,results FROM interest_calculations')[0]
        calculation_id, inputs_json, results_json = stored
        inputs=json.loads(inputs_json)
        results=json.loads(results_json)
        self.assertEqual(inputs['carry_lots'], [
            {'source_year': 2021, 'amount': 40.0},
            {'source_year': 2022, 'amount': 50.0},
        ])
        self.assertEqual(results['ebitda'], 1010.0)
        self.assertEqual(results['limit'], 303.0)
        self.assertEqual(results['allowed_carry'], 50.0)
        self.assertEqual(results['allowed_current'], 253.0)
        self.assertEqual(results['excess_current_by_limit'], 147.0)
        self.assertEqual(results['carry_remaining'], 0.0)
        self.assertEqual(results['expired_carry'], 40.0)

        reopened = self.client.get(f'/intereses-ebitda?calculation_id={calculation_id}')
        self.assertEqual(reopened.status_code, 200)
        self.assertIn(b'value="1000.0"', reopened.data)
        self.assertIn(b'value="500.0"', reopened.data)
        self.assertIn(b'value="2022"', reopened.data)
        self.assertIn(b'253.00', reopened.data)
        self.assertIn(b'147.00', reopened.data)

        report = self.client.get('/informes/generar.pdf?company=Comercial%20Andina%20S.A.C.&year=2026')
        self.assertEqual(report.status_code, 200)
        self.assertIn(b'253.00', self.extract_pdf_stream_text(report.data))
        self.assertIn(b'147.00', self.extract_pdf_stream_text(report.data))
        report.close()

    def test_legacy_interest_calculation_can_still_be_reopened_and_reported(self):
        user_id=self.query('SELECT id FROM users WHERE email=?',('test@example.com',))[0][0]
        connection=sqlite3.connect(application.DB)
        try:
            cursor=connection.execute(
                'INSERT INTO interest_calculations(user_id,company,exercise_year,inputs,results,created_at) VALUES(?,?,?,?,?,?)',
                (user_id,'Empresa histórica S.A.C.',2025,
                 json.dumps({'prior_taxable_income':1000,'prior_losses':0,'prior_interest_expense':0,
                             'prior_interest_income':0,'prior_depreciation':0,'prior_amortization':0,
                             'current_interest_expense':350,'current_interest_income':0,
                             'carried_interest':0,'carry_year':0,'exception_confirmed':False}),
                 json.dumps({'prior_net_interest':0,'ebitda':1000,'limit':300,'current_net_interest':350,
                             'allowed_current':300,'allowed_carry':0,'excess_current':50,
                             'carry_remaining':0,'expired_carry':0,
                             'status':'Cálculo preliminar anterior.'}),
                 '2025-12-01T10:00:00'),
            )
            calculation_id=cursor.lastrowid
            connection.commit()
        finally:
            connection.close()

        reopened=self.client.get(f'/intereses-ebitda?calculation_id={calculation_id}')
        self.assertEqual(reopened.status_code,200)
        self.assertIn(b'Registro legado',reopened.data)
        self.assertIn(b'300.00',reopened.data)
        report=self.client.get('/informes/generar.pdf?company=Empresa%20hist%C3%B3rica%20S.A.C.&year=2025')
        self.assertEqual(report.status_code,200)
        self.assertIn(b'300.00',self.extract_pdf_stream_text(report.data))
        report.close()

    def test_interest_exception_is_pending_and_negative_net_is_not_deductible(self):
        response = self.client.post('/intereses-ebitda', data={
            'company': 'Empresa de prueba S.A.C.',
            'exercise_year': '2026',
            'prior_taxable_income': '1000',
            'prior_losses': '0',
            'prior_interest_expense': '0',
            'prior_interest_income': '0',
            'prior_interest_nondeductible': '0',
            'prior_depreciation': '0',
            'prior_amortization': '0',
            'current_interest_expense': '400',
            'current_interest_income': '0',
            'current_exempt_interest_income': '0',
            'excluded_exempt_interest_income': '0',
            'exception_type': 'income_threshold',
            'net_income_uit': '2400',
            'exception_detail': 'Declaración anual por revisar',
        }, follow_redirects=True)
        self.assertEqual(response.status_code, 200)
        saved = json.loads(self.query('SELECT results FROM interest_calculations')[0][0])
        self.assertEqual(saved['current_net_interest'], 400.0)
        self.assertEqual(saved['allowed_current'], 300.0)
        self.assertEqual(saved['excess_current'], 100.0)
        self.assertIn('Posible excepción', saved['exception_status'])
        self.assertIn('Se conserva el escenario ordinario', saved['status'])

        response = self.client.post('/intereses-ebitda', data={
            'company': 'Empresa de prueba S.A.C.',
            'exercise_year': '2026',
            'prior_taxable_income': '1000',
            'prior_losses': '0',
            'prior_interest_expense': '0',
            'prior_interest_income': '0',
            'prior_interest_nondeductible': '0',
            'prior_depreciation': '0',
            'prior_amortization': '0',
            'current_interest_expense': '10',
            'current_interest_income': '100',
            'current_exempt_interest_income': '0',
            'excluded_exempt_interest_income': '0',
            'exception_type': 'none',
        }, follow_redirects=True)
        self.assertEqual(response.status_code, 200)
        negative_net = json.loads(self.query('SELECT results FROM interest_calculations ORDER BY id DESC LIMIT 1')[0][0])
        self.assertEqual(negative_net['current_interest_raw'], -90.0)
        self.assertEqual(negative_net['current_net_interest'], 0.0)
        self.assertEqual(negative_net['deductible_total'], 0.0)

    def test_qualified_bond_exception_checks_each_statutory_condition(self):
        response=self.client.post('/intereses-ebitda',data={
            'company':'Emisor de prueba S.A.C.','exercise_year':'2026',
            'prior_taxable_income':'1000','prior_losses':'0',
            'prior_interest_expense':'0','prior_interest_income':'0',
            'prior_interest_nondeductible':'0','prior_depreciation':'0','prior_amortization':'0',
            'current_interest_expense':'400','current_interest_income':'0',
            'current_exempt_interest_income':'0','excluded_exempt_interest_income':'0','exception_type':'qualified_bonds',
            'special_interest_amount':'100','qualified_bond_primary_offer':'si',
            'qualified_bond_nominative':'si','qualified_bond_unrelated_investors':'4',
            'exception_detail':'Revisar prospecto y constancia de colocación.',
        },follow_redirects=True)
        self.assertEqual(response.status_code,200)
        saved=json.loads(self.query('SELECT results FROM interest_calculations ORDER BY id DESC LIMIT 1')[0][0])
        self.assertFalse(saved['qualified_bond_check']['criteria_met'])
        self.assertIn('no confirman todas las condiciones',saved['exception_status'])
        self.assertEqual(saved['allowed_current'],300.0)

        response=self.client.post('/intereses-ebitda',data={
            'company':'Emisor de prueba S.A.C.','exercise_year':'2026',
            'prior_taxable_income':'1000','prior_losses':'0',
            'prior_interest_expense':'0','prior_interest_income':'0',
            'prior_interest_nondeductible':'0','prior_depreciation':'0','prior_amortization':'0',
            'current_interest_expense':'400','current_interest_income':'0',
            'current_exempt_interest_income':'0','excluded_exempt_interest_income':'0','exception_type':'qualified_bonds',
            'special_interest_amount':'100','qualified_bond_primary_offer':'si',
            'qualified_bond_nominative':'si','qualified_bond_unrelated_investors':'5',
            'exception_detail':'Revisar prospecto y constancia de colocación.',
        },follow_redirects=True)
        self.assertEqual(response.status_code,200)
        saved=json.loads(self.query('SELECT results FROM interest_calculations ORDER BY id DESC LIMIT 1')[0][0])
        self.assertTrue(saved['qualified_bond_check']['criteria_met'])
        self.assertIn('pueden deducirse aun si lo exceden',saved['exception_status'])

    def test_exempt_interest_offset_excludes_qualifying_statutory_amounts(self):
        response=self.client.post('/intereses-ebitda',data={
            'company':'Empresa de prueba S.A.C.','exercise_year':'2026',
            'prior_taxable_income':'1000','prior_losses':'0',
            'prior_interest_expense':'0','prior_interest_income':'0',
            'prior_interest_nondeductible':'0','prior_depreciation':'0','prior_amortization':'0',
            'current_interest_expense':'400','current_interest_income':'0',
            'current_exempt_interest_income':'100','excluded_exempt_interest_income':'40',
            'exception_type':'none',
        },follow_redirects=True)
        self.assertEqual(response.status_code,200)
        saved=json.loads(self.query('SELECT results FROM interest_calculations ORDER BY id DESC LIMIT 1')[0][0])
        self.assertEqual(saved['eligible_exempt_interest_income'],60.0)
        self.assertEqual(saved['exempt_interest_offset'],60.0)
        self.assertEqual(saved['deductible_total'],240.0)

    def test_reports_are_searchable_paginated_and_previewable(self):
        for index in range(12):
            self.add_case(company=f'Empresa Informe {index:02d}')
        report_directory=application.REPORT_DIR
        report_directory.mkdir(parents=True,exist_ok=True)
        user_id=self.query('SELECT id FROM users WHERE email=?',('test@example.com',))[0][0]
        connection=sqlite3.connect(application.DB)
        try:
            for index in range(12):
                filename=f'preview-{index:02d}.pdf'
                (report_directory/filename).write_bytes(b'%PDF-1.4 test')
                connection.execute(
                    'INSERT INTO reports(user_id,filename,created_at,report_code,company,operation_type,exercise_year,report_type,cases_count) VALUES(?,?,?,?,?,?,?,?,?)',
                    (user_id,filename,f'2026-11-{index+1:02d}T12:00:00',f'INF-{index+1:03d}',f'Empresa Informe {index:02d}','Servicios del exterior',2026,'completo',1),
                )
            connection.commit()
        finally:
            connection.close()

        first_page=self.client.get('/informes')
        self.assertEqual(first_page.status_code,200)
        self.assertIn(b'Informes generados',first_page.data)
        self.assertNotIn(b'Generar nuevo informe',first_page.data)
        self.assertNotIn(b'new-report-dialog',first_page.data)
        self.assertIn(b'Mostrando 1 \xe2\x80\x93 5 de 12 informes',first_page.data)
        self.assertIn(b'INF-012',first_page.data)
        self.assertNotIn(b'INF-007',first_page.data)
        self.assertIn(b'page=2',first_page.data)
        second_page=self.client.get('/informes?page=2')
        self.assertEqual(second_page.status_code,200)
        self.assertIn(b'INF-007',second_page.data)
        self.assertIn(b'Mostrando 6 \xe2\x80\x93 10 de 12 informes',second_page.data)
        filtered=self.client.get('/informes?q=Empresa%20Informe%2004')
        self.assertIn(b'INF-005',filtered.data)
        self.assertNotIn(b'INF-004',filtered.data)
        self.assertEqual(self.client.get('/informes?page=0').status_code,400)
        preview=self.client.get('/informes/guardado/12?preview=1')
        self.assertEqual(preview.status_code,200)
        self.assertTrue(preview.headers['Content-Disposition'].startswith('inline;'))
        preview.close()
        download=self.client.get('/informes/guardado/12')
        self.assertTrue(download.headers['Content-Disposition'].startswith('attachment;'))
        download.close()

    def test_formal_word_report_template_is_valid_and_has_required_sections(self):
        response=self.client.get('/plantillas/informe.docx')
        self.assertEqual(response.status_code,200)
        self.assertEqual(response.mimetype,'application/vnd.openxmlformats-officedocument.wordprocessingml.document')
        self.assertIn('Plantilla_Informe_Tributario_TRIBUANALISIS.docx',response.headers['Content-Disposition'])
        document=zipfile.ZipFile(BytesIO(response.data))
        self.assertIsNone(document.testzip())
        xml=ElementTree.fromstring(document.read('word/document.xml'))
        text=' '.join(node.text or '' for node in xml.iter('{http://schemas.openxmlformats.org/wordprocessingml/2006/main}t'))
        for section in (
            'INFORME TÉCNICO DE ANÁLISIS TRIBUTARIO',
            '1. OBJETIVO Y ALCANCE',
            '5. INTERESES Y EBITDA TRIBUTARIO (SI CORRESPONDE)',
            '6. JURISDICCIONES ESPECIALES (SI CORRESPONDE)',
            '7. DETERMINACIÓN DEL REPARO Y EFECTO TRIBUTARIO',
            '8. BASE NORMATIVA Y FUENTES',
            '9. CONCLUSIONES',
            '10. RECOMENDACIONES',
            '11. ANEXOS Y EVIDENCIA',
            'MATRIZ DE EVALUACIÓN DE OPERACIONES',
        ):
            self.assertIn(section,text)
        self.assertIn('word/styles.xml',document.namelist())
        document.close()
        response.close()

    def test_jurisdictions_regime_assessment_and_dashboard_render(self):
        response = self.client.get('/jurisdicciones')
        self.assertEqual(response.status_code, 200)
        self.assertIn(b'Anguila', response.data)
        self.assertEqual(self.client.get('/nuevo-analisis').status_code, 200)
        self.assertEqual(self.client.get('/evaluar').status_code, 200)
        added = self.client.post('/jurisdicciones', data={
            'name': 'Territorio de prueba',
            'official_name': 'Territorio de prueba',
            'jurisdiction_type': 'Territorio',
            'legal_basis': 'Pendiente de validación',
            'effective_from': '2026-01-01',
            'source': 'https://www.sunat.gob.pe/legislacion/',
            'latitude': '10',
            'longitude': '-20',
            'is_annex1': 'on',
        })
        self.assertEqual(added.status_code, 302)
        jurisdiction_id = self.query('SELECT id FROM jurisdictions WHERE name=?', ('Territorio de prueba',))[0][0]
        self.client.post('/jurisdicciones', data={
            'action': 'edit',
            'jurisdiction_id': str(jurisdiction_id),
            'name': 'Territorio de prueba',
            'official_name': 'Territorio de prueba',
            'jurisdiction_type': 'Territorio',
            'legal_basis': 'Artículo de prueba',
            'effective_from': '2026-02-01',
            'source': 'https://www.sunat.gob.pe/legislacion/',
            'latitude': '11',
            'longitude': '-21',
            'is_annex1': 'on',
        })
        self.client.post('/regimenes/evaluar', data={
            'regime_name': 'Régimen de prueba',
            'jurisdiction': 'Territorio de prueba',
            'transparency': 'desconocido',
            'information_exchange': 'si',
            'effective_tax': 'no',
            'economic_substance': 'desconocido',
            'access_conditions': 'si',
        })
        dashboard = self.client.get('/dashboard')
        history = self.client.get('/historial?year=2026&country=Anguila')
        reports = self.client.get('/informes')
        calculator = self.client.get('/intereses-ebitda')
        guide = self.client.get('/normativa')
        profile = self.client.get('/perfil')
        self.assertEqual(dashboard.status_code, 200)
        self.assertIn(b'Gastos, intereses y jurisdicciones', dashboard.data)
        self.assertIn(b'dashboard-hero.png', dashboard.data)
        self.assertIn(b'world-map-operations.png', dashboard.data)
        for asset in ['dashboard-hero.png','sidebar-trade-art.png','world-map-operations.png']:
            asset_response=self.client.get(f'/static/images/{asset}')
            self.assertEqual(asset_response.status_code,200)
            self.assertTrue(asset_response.data.startswith(b'\x89PNG\r\n\x1a\n'))
            asset_response.close()
        self.assertEqual(history.status_code, 200)
        self.assertEqual(reports.status_code, 200)
        self.assertEqual(calculator.status_code, 200)
        self.assertEqual(guide.status_code, 200)
        self.assertEqual(profile.status_code, 200)
        versions = self.query('SELECT COUNT(*) FROM jurisdiction_versions WHERE jurisdiction_id=?', (jurisdiction_id,))[0][0]
        assessments = self.query('SELECT COUNT(*) FROM regime_assessments')[0][0]
        self.assertEqual(versions, 2)
        self.assertEqual(assessments, 1)

    def test_analysis_form_renders_generated_art_and_keeps_input_fields(self):
        response = self.client.get('/nuevo-analisis')
        self.assertEqual(response.status_code, 200)
        self.assertIn(b'analysis-operation-hero.png', response.data)
        self.assertIn(b'jurisdiction-warning.png', response.data)
        self.assertIn(b'enctype="multipart/form-data"', response.data)
        for field in ('company', 'tax_year', 'amount', 'supplier_country', 'preferential_regime', 'business_related', 'document'):
            self.assertIn(f'name="{field}"'.encode(), response.data)
        for asset in ('analysis-operation-hero.png', 'jurisdiction-warning.png'):
            asset_response = self.client.get(f'/static/images/{asset}')
            self.assertEqual(asset_response.status_code, 200)
            self.assertTrue(asset_response.data.startswith(b'\x89PNG\r\n\x1a\n'))
            asset_response.close()

    def test_jurisdictions_page_renders_generated_banner_and_management_forms(self):
        response = self.client.get('/jurisdicciones')
        self.assertEqual(response.status_code, 200)
        self.assertIn(b'jurisdictions-hero.png', response.data)
        self.assertIn(b'jurisdictions-traceability-hero.png', response.data)
        self.assertIn(b'Trazabilidad normativa', response.data)
        self.assertIn(b'Jurisdicciones registradas', response.data)
        self.assertIn(b'D.S. N.\xc2\xba 234-2026-EF', response.data)
        self.assertIn(b'26 de noviembre de 2026', response.data)
        self.assertIn(b'data-annex-version="2026"', response.data)
        self.assertIn(b'Agregar jurisdicci\xc3\xb3n', response.data)
        self.assertIn(b'R\xc3\xa9gimen fiscal preferencial', response.data)
        self.assertIn(b'jurisdictionMap', response.data)
        self.assertIn(b'type="reset"', response.data)
        for field in ('name', 'official_name', 'jurisdiction_type', 'effective_from', 'source', 'latitude', 'longitude', 'regime_name', 'transparency', 'information_exchange', 'effective_tax', 'economic_substance', 'access_conditions'):
            self.assertIn(f'name="{field}"'.encode(), response.data)
        for asset in ('jurisdictions-hero.png', 'jurisdictions-traceability-hero.png'):
            asset_response = self.client.get(f'/static/images/{asset}')
            self.assertEqual(asset_response.status_code, 200)
            self.assertTrue(asset_response.data.startswith(b'\x89PNG\r\n\x1a\n'))
            asset_response.close()

    def test_normative_guide_renders_searchable_sources_and_verified_references(self):
        response = self.client.get('/normativa')
        self.assertEqual(response.status_code, 200)
        self.assertNotIn(b'Base legal (SUNAT)', response.data)
        for label in ('Ley del Impuesto a la Renta', 'Reglamento de la Ley del Impuesto a la Renta', 'Criterios y fuentes SUNAT', 'Otras normas y criterios'):
            self.assertIn(label.encode(), response.data)
        article_data = re.search(rb'<script type="application/json" id="guideArticlesData">(.*?)</script>', response.data, re.S)
        self.assertIsNotNone(article_data)
        articles = json.loads(article_data.group(1).decode())
        articles_by_id = {article['id']: article for article in articles}
        self.assertTrue({
            'lir-37a', 'lir-44m', 'lir-46', 'lir-76', 'rlir-21', 'rlir-82',
            'rlir-83', 'rlir-84', 'rlir-85', 'rlir-86', 'rlir-87',
            'rlir-anexo-1', 'rlir-108-119',
            'sunat-informe-64', 'otras-cdi',
        }.issubset(articles_by_id))
        self.assertIn('no es el artículo que establece el límite general de intereses', articles_by_id['lir-46']['interpretation'].lower())
        self.assertIn('no es una regla general', articles_by_id['rlir-82']['interpretation'].lower())
        self.assertIn('RER', articles_by_id['rlir-85']['interpretation'])
        self.assertEqual(articles_by_id['rlir-86']['points_heading'], '¿Cómo se identifica?')
        self.assertTrue(all(article['url'].startswith('https://') for article in articles))
        self.assertIn(b'id="guideResultCount">8 art\xc3\xadculos</span>', response.data)
        self.assertIn(b'normative-guide.js', response.data)
        self.assertIn(b'guideSearch', response.data)
        self.assertIn(b'guide-summary-grid', response.data)
        self.assertIn(b'id="guideArticlePurpose"', response.data)
        self.assertNotIn(b'normative-guide-art32.png', response.data)
        for asset in (
            'normative-guide-hero.png',
            'normative-guide-interpretation.png',
            'normative-guide-identification.png',
            'normative-guide-preferential-regime.png',
            'normative-guide-example.png',
            'normative-guide-alert.png',
            'normative-guide-related.png',
            'normative-guide-purpose.png',
            'normative-guide-requirements.png',
            'normative-guide-example-card.png',
        ):
            asset_response = self.client.get(f'/static/images/{asset}')
            self.assertEqual(asset_response.status_code, 200)
            self.assertTrue(asset_response.data.startswith(b'\x89PNG\r\n\x1a\n'))
            self.assertEqual(asset_response.data[25], 6)
            asset_response.close()

    def test_tax_effect_uses_user_entered_rate_and_persists(self):
        response = self.client.post('/informes/efecto', data={
            'company': 'Empresa de prueba S.A.C.',
            'exercise_year': '2026',
            'accounting_result': '1000',
            'additions': '100',
            'deductions': '50',
            'losses': '150',
            'tax_rate': '20',
        })
        self.assertEqual(response.status_code, 302)
        result = self.query('SELECT results FROM tax_effect_calculations')[0][0]
        self.assertIn('"taxable_income": 900.0', result)
        self.assertIn('"estimated_tax": 180.0', result)

    def test_upload_is_private_and_validated(self):
        response = self.client.post('/nuevo-analisis', data={
            'company': 'Empresa de prueba',
            'tax_year': '2026',
            'amount': '25',
            'currency': 'PEN',
            'operation_type': 'Servicios de consultoría',
            'description': 'Servicio con sustento.',
            'business_related': 'si',
            'has_receipt': 'si',
            'document': (BytesIO(b'%PDF-1.7\nsample'), 'contract.pdf'),
        }, content_type='multipart/form-data', follow_redirects=True)
        self.assertEqual(response.status_code, 200)
        attachment = self.query('SELECT id,filename FROM attachments')[0]
        self.assertTrue((application.UPLOAD / attachment[1]).is_file())
        self.assertNotIn('static', str(application.UPLOAD))
        download = self.client.get(f'/archivo/{attachment[0]}')
        self.assertEqual(download.status_code, 200)
        self.assertEqual(download.data, b'%PDF-1.7\nsample')
        download.close()
        backup = self.client.get('/backup')
        self.assertEqual(backup.status_code, 200)
        with zipfile.ZipFile(BytesIO(backup.data)) as archive:
            self.assertIn('database.db', archive.namelist())
            self.assertTrue(any(name.startswith('instance/uploads/') for name in archive.namelist()))
        backup.close()

    def test_edit_preserves_a_prior_revision_and_pdf_is_saved(self):
        self.add_case()
        case_id = self.query('SELECT id FROM cases')[0][0]
        response = self.client.post(f'/caso/{case_id}/editar', data={
            'company': 'Empresa editada',
            'tax_year': '2026',
            'amount': '125',
            'currency': 'PEN',
            'operation_type': 'Servicios del exterior',
            'description': 'Servicio revisado.',
            'business_related': 'si',
            'has_receipt': 'si',
            'related_party': 'no',
            'intermediary': 'no',
            'preferential_regime': 'no',
            'regime_known': 'si',
        }, follow_redirects=True)
        self.assertEqual(response.status_code, 200)
        revisions = self.query('SELECT COUNT(*) FROM case_revisions WHERE case_id=?', (case_id,))[0][0]
        self.assertEqual(revisions, 1)
        edited_status=self.query('SELECT status FROM cases WHERE id=?',(case_id,))[0][0]
        self.assertEqual(edited_status,'Analizado')
        pdf = self.client.get(f'/informes/generar.pdf?case_id={case_id}')
        self.assertEqual(pdf.status_code, 200)
        self.assertTrue(pdf.data.startswith(b'%PDF'))
        pdf.close()
        saved = self.query('SELECT filename FROM reports')[0][0]
        self.assertTrue((application.REPORT_DIR / saved).is_file())


if __name__ == '__main__':
    unittest.main()
