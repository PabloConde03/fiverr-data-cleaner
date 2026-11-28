# fiverr-data-cleaner

CLI para gestionar pedidos de limpieza de Excel/CSV de Fiverr: una carpeta aislada por pedido, limpieza reproducible, exportación profesional (.xlsx + .csv) y un reporte de entrega con el mensaje para el cliente ya redactado.

Los archivos originales del cliente (`01_raw/`) **nunca se modifican**.

## Instalación

Requiere Python 3.10+.

```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

## Flujo de trabajo

```powershell
# 1. Crear el pedido -> orders/2026-11-28_acme-corp/{01_raw,02_cleaned}
python main.py new --client "Acme Corp"

# 2. Copiar los archivos del cliente en orders/2026-11-28_acme-corp/01_raw/

# 3. Procesar (basta un nombre parcial si es único)
python main.py run --order acme-corp

# 4. Entregar los archivos de 02_cleaned/ y pegar el mensaje de delivery_report.md

# 5. Cuando Fiverr cierre el pedido, borrar los datos del cliente
python main.py purge --order acme-corp
```

`python main.py list` muestra todos los pedidos y su estado.

## Paquetes de Fiverr

### Básico: limpieza estándar

Cabeceras limpias, espacios normalizados, filas y columnas vacías eliminadas y duplicados exactos eliminados. Siempre se aplica.

```powershell
python main.py run --order acme-corp
```

### Estándar: + validación de emails, fechas y deduplicación por clave

```powershell
python main.py run --order acme-corp --clean-emails Email --fix-dates "Signup Date" --dedup-col Email
```

### Premium: + unión de archivos y división de nombres

```powershell
python main.py run --order acme-corp --merge --split-name "Full Name" --clean-emails Email --invalid-emails drop --fix-dates "Signup Date" "Last Purchase" --date-order dmy --dedup-col Email
```

## Opciones de `run`

| Flag | Qué hace |
|---|---|
| `--merge` | Une todos los archivos de `01_raw/` en `master_cleaned`. Las columnas se emparejan por nombre (sin distinguir mayúsculas); si faltan columnas en algún archivo se dejan vacías y se avisa en el reporte. |
| `--dedup-col COL` | Elimina duplicados por una columna (email, ID…) conservando el primer registro. Ignora mayúsculas y espacios; las filas con la clave vacía no se eliminan. |
| `--split-name COL` | Añade `First Name` y `Last Name` junto a la columna original. Soporta `Apellido, Nombre`, quita tratamientos (`Mr.`, `Dr.`, `Sra.`) y respeta `O'Neil`, `McDonald` o `de la Cruz`. |
| `--fix-dates COL [COL…]` | Convierte fechas mixtas a `YYYY-MM-DD` (`03/04/24`, `2024.3.4`, `March 4, 2024`, `4 de marzo de 2024`, números de serie de Excel…). Los valores que no son fechas se mantienen tal cual y se listan en el reporte. |
| `--date-order mdy\|dmy` | Cómo leer fechas ambiguas como `03/04/2024`. Por defecto `mdy` (EE. UU.). El reporte indica cuántas fechas fueron ambiguas. |
| `--clean-emails COL [COL…]` | Pasa los emails a minúsculas, quita espacios y `mailto:`, y los valida. |
| `--invalid-emails flag\|drop` | `flag` (por defecto) añade la columna `<COL> Status` con `valid`/`invalid`/`empty`; `drop` elimina las filas inválidas (las vacías se conservan). |

Los nombres de columna no distinguen mayúsculas. Si una columna no existe en ningún archivo, el comando se detiene y muestra las columnas disponibles.

## Qué se garantiza

- **Datos intactos:** todo se lee como texto (`dtype=str`, `keep_default_na=False`), así que `00123`, los teléfonos, los IDs largos y valores como `NA` no se alteran.
- **Encoding y separador automáticos:** `utf-8`, `utf-8-sig`, `cp1252` y `latin-1`; separadores `,`, `;`, tabulador y `|`. Las tildes, eñes y `€` se conservan.
- **Excel profesional:** cabecera en negrita, autofiltro, primera fila fija y ancho de columnas ajustado. Los números que se pueden convertir sin perder nada se guardan como números; los ceros a la izquierda y los IDs de más de 15 dígitos se quedan como texto. Las celdas que empiezan por `=` se guardan como texto, nunca como fórmulas.
- **CSV en `utf-8-sig`**, para que Excel en Windows muestre bien los acentos.
- **Excel con varias hojas:** solo se procesa la primera hoja y el reporte lo avisa.

## Privacidad

- `.gitignore` excluye `orders/*` salvo `orders/_template_order/`, así que los datos de clientes no se suben a GitHub.
- `purge` sobrescribe con ceros y elimina los archivos de `01_raw/` y `02_cleaned/`, conservando el `delivery_report.md` como registro. Con `--all` borra la carpeta entera y con `-y` no pide confirmación.
- En discos SSD y sistemas de archivos con journaling, sobrescribir no garantiza que los datos sean irrecuperables. Usa además el cifrado de disco (BitLocker o FileVault).

## Estructura

```
main.py              CLI (new, run, purge, list)
core/loader.py       detección de encoding y separador, carga segura como texto
core/cleaner.py      cabeceras, espacios, vacíos y duplicados
core/transformer.py  merge, split-name, fix-dates y clean-emails
core/exporter.py     .xlsx formateado, .csv y delivery_report.md
orders/              un pedido por carpeta (ignorado por git)
```
