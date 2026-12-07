# TRIBUANALISIS SEM 14

Plataforma académica local para documentar operaciones empresariales y practicar su evaluación tributaria peruana.

## Requisitos
- Windows 10/11
- Python 3.10 o superior
- Conexión a internet para instalar dependencias y cargar las tipografías web (la aplicación funciona localmente después de instalar los paquetes).

## Instalación y ejecución
1. Descomprime el ZIP.
2. Abre la carpeta `TRIBUANALISIS_SEM_14` en Visual Studio Code o en el Explorador de Windows.
3. Ejecuta con doble clic `INICIAR_TRIBUANALISIS.bat`, o abre PowerShell en esa carpeta y ejecuta:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -r requirements.txt
python app.py
```

4. La aplicación se sirve en `http://127.0.0.1:5000` y abre el navegador predeterminado (Microsoft Edge si está configurado como predeterminado).
5. Crea una cuenta desde la pantalla de acceso.

## Despliegue en Render

El `Procfile` y `render.yaml` inician la aplicación con Gunicorn en el puerto asignado por Render y precargan Flask antes de crear workers. `render.yaml` configura además el disco persistente montado en `/var/data`. La base SQLite, los documentos, los PDFs y la clave de sesión generada se almacenan bajo `RENDER_DISK_PATH`, por lo que sobreviven a los reinicios del servicio. `init_db()` se ejecuta al importar la aplicación, tanto con Gunicorn como al iniciar `python app.py`.

Para publicarla, sube el código a un repositorio GitHub y crea un **Blueprint** en Render seleccionando ese repositorio y su `render.yaml`. La configuración solicita el plan de pago inicial `0.5c-512mb` (Starter), conserva una sola instancia y adjunta el disco; Render no admite discos persistentes en servicios gratuitos. Revisa el costo vigente del servicio y del disco antes de confirmar la creación. Al finalizar el despliegue, Render entrega una URL pública; registra una cuenta desde `/register`.

En Render también puedes configurar las rutas individualmente:

- `RENDER_DISK_PATH`: raíz del disco persistente; por defecto usa `database.db`, `uploads/` y `reports/` dentro de esa raíz.
- `DATABASE_PATH`: ruta de SQLite, relativa al proyecto o absoluta.
- `UPLOAD_DIR`: carpeta privada de documentos adjuntos.
- `REPORTS_DIR`: carpeta de informes PDF.
- `SECRET_KEY`: clave estable y secreta para firmar las sesiones. Configúrala como variable de entorno; el blueprint de Render genera una automáticamente.

Al usar por primera vez una ruta de almacenamiento nueva, si existe la base SQLite local se copia sin reemplazar una base ya presente en el destino. Los archivos de `instance/uploads/`, `static/uploads/` y `reports/` también se copian cuando aún no existen en su destino; las fuentes no se borran. Los datos locales no se incluyen en Git: `.gitignore` excluye la base, sesiones, adjuntos, PDFs y entornos virtuales. Si necesitas migrar datos locales o de un servicio anterior, descarga un respaldo antes del cambio y transfiérelo al disco persistente; no retires el almacenamiento antiguo hasta verificar la restauración. Los discos persistentes deben permanecer asociados al servicio y montados en la misma ruta.

## Estructura
- `app.py`: aplicación Flask, autenticación, SQLite, clasificación preliminar y rutas.
- `templates/`: páginas HTML.
- `static/css/`: estilos y diseño adaptable.
- `static/js/`: interacción del menú de usuario y visualización de contraseña.
- `static/images/`: portada, fichas temáticas y arte original del dashboard (`dashboard-hero.png`, `sidebar-trade-art.png`, `world-map-operations.png`).
- `static/samples/`: documento demostrativo de imagen.
- `instance/uploads/`: documentos cargados; se guardan fuera del directorio público de recursos estáticos.
- `reports/`: informes PDF generados y guardados para descarga autenticada.
- `database.db`: se crea automáticamente al iniciar la aplicación.
- `INICIAR_TRIBUANALISIS.bat`: crea el entorno, instala dependencias y ejecuta el servidor.

## Secciones principales
- Inicio.
- Analizar operación: empresa, ejercicio, moneda, proveedor, jurisdicción, vinculación, régimen y documentos.
- Intereses y EBITDA: límite referencial, arrastres por ejercicio, validación declarada de excepciones y registro persistente.
- Jurisdicciones especiales: consulta del Anexo 1, mapa interactivo, edición de registros y trazabilidad de fuentes/fechas.
- Historial de análisis: búsqueda y filtros por empresa, jurisdicción, operación, ejercicio y resultado; las ediciones guardan versiones anteriores.
- Informes tributarios: vista previa, PDF por filtros o por operación y estimación aritmética del efecto tributario con tasa ingresada por el usuario.
- Guía normativa: enlaces oficiales SUNAT/MEF y explicación académica de las reglas principales.
- Perfil y créditos: cuenta y equipo de trabajo.
- La importación CSV/XLSX sigue disponible desde Historial e Informes.

## Plantillas de importación
En la sección **Importar archivos** se pueden descargar:
- Plantilla CSV.
- Plantilla Excel XLSX.
- Documento demostrativo PDF.
- Imagen demostrativa JPG.

Para importar filas automáticamente, usa CSV o XLSX con encabezados como:
`empresa`, `ruc`, `fecha`, `importe`, `tipo_operacion`, `descripcion`, `relacionado_negocio`, `comprobante`, `medio_pago`.

Los valores recomendados para `relacionado_negocio` son `si`, `no` o `no_se`; para `comprobante`, `si`, `no` o `pendiente`.

## Clasificación y límites
La clasificación automática es un **filtro académico preliminar** que utiliza los datos proporcionados para sugerir una ruta de revisión. No constituye una opinión tributaria definitiva ni sustituye el análisis de la Ley del Impuesto a la Renta, su Reglamento, la Ley del IGV, la documentación real, las excepciones ni la vigencia por ejercicio gravable.

La aplicación no declara automáticamente no deducible una operación por el país del proveedor. La lista inicial del Anexo 1 se contrasta con la fuente oficial de SUNAT, pero la fecha de vigencia por ejercicio debe verificarse y puede actualizarse desde el módulo de Jurisdicciones. El evaluador de regímenes preferenciales conserva las respuestas como información pendiente de validación.

La calculadora de intereses utiliza una referencia de 30% del EBITDA tributario anterior y permite registrar un arrastre de un ejercicio de origen por cálculo. Verifica las excepciones del numeral 2 del inciso a) del artículo 37 de la LIR y el detalle del arrastre de cada ejercicio antes de usar los resultados. El efecto tributario utiliza exclusivamente los importes y la tasa ingresados por el usuario; no determina una obligación definitiva.

La plataforma diferencia la revisión del Impuesto a la Renta y la del IGV: que un gasto no sea deducible para renta no determina automáticamente el tratamiento del crédito fiscal, y viceversa. Los límites, tasas y excepciones deben validarse antes de determinar un reparo o impuesto.

## Datos y privacidad
Los registros se guardan localmente en `database.db`; los documentos se guardan en `instance/uploads/`, la clave de sesión generada en `instance/secret_key` y los informes PDF en `reports/`. Desde Informes puedes descargar un ZIP de respaldo de la base de datos, documentos y PDFs. Conserva también una copia de `instance/secret_key` para mantener sesiones al restaurar la instalación. La aplicación migra sin borrar los archivos que encuentre en directorios locales anteriores. En Render, configura `RENDER_DISK_PATH` y `SECRET_KEY` para mantener los datos y las sesiones tras un reinicio.

## Detener el servidor
En la terminal donde se ejecuta Flask, presiona `Ctrl + C`.
