# CLAUDE.md — fiverr-data-cleaner (motor)

Guía para agentes que trabajan dentro de este repositorio. El contexto de negocio está en `../CLAUDE.md`; la documentación pública está en `README.md` y `CONTRIBUTING.md`.

## Qué es

CLI en Python que limpia ficheros Excel/CSV de clientes, uno por pedido. Pipeline: **load → base clean → (merge) → transform → dedupe → export → delivery report**.

| Fichero | Responsabilidad |
|---|---|
| `main.py` | CLI (`new`, `list`, `run`, `purge`), resolución de pedidos, orden del pipeline, límites de paquete (`PACKAGE_LIMITS`). |
| `core/loader.py` | Lectura segura: todo como `str`, detección de encoding (utf-8-sig → utf-8 → cp1252 → latin-1) y separador. |
| `core/cleaner.py` | Limpieza base y pura: cabeceras, espacios, filas/columnas vacías, duplicados exactos y por clave. |
| `core/transformer.py` | Transformaciones opt-in por flag: emails, capitalización, nombres, split de nombre/dirección, teléfonos, fechas, moneda, merge. |
| `core/exporter.py` | `.xlsx` (formato, autofiltro, fórmulas de Summary), `.csv` con BOM UTF-8, y `delivery_report.md`. |

## Invariantes (no romper)

- **Valores siempre `str` tras la carga** (`dtype=str`, `keep_default_na=False`, `na_filter=False`).
- **Las funciones de `core/` son puras**: devuelven un DataFrame nuevo (`df.copy()`), nunca mutan la entrada. Cada transformación devuelve `(df, summary)`, y el `summary` es una frase para el informe.
- **Números en Excel solo si son exactos**: `_SAFE_INT_RE` (≤15 dígitos, sin ceros a la izquierda) y `_SAFE_DEC_RE`. Lo demás se queda texto.
- **Celdas que empiezan por `=` en `.xlsx` se fuerzan a texto** (`data_type = "s"`). Ver deuda técnica sobre `.csv`.
- **`orders/` está en `.gitignore`** salvo `orders/_template_order/`. No quitar esa regla.
- **`purge` sobrescribe con ceros antes de borrar.** No cambiar ese comportamiento sin decisión explícita.
- `--merge` solo actúa con más de un fichero legible.

## Tests y lint

```powershell
.\.venv\Scripts\python.exe -m pytest          # 91 tests en verde a fecha de esta guía
.\.venv\Scripts\python.exe -m ruff check .    # reglas en pyproject.toml: E,F,W,I,UP,B; line-length 120
```

- `tests/test_cli.py` es end-to-end con `tmp_path` y `monkeypatch` sobre `main.ROOT`/`ORDERS_DIR`; no toca `orders/` real.
- CI (`.github/workflows/ci.yml`): ruff en Ubuntu; pytest en Ubuntu y Windows con Python 3.10–3.13; smoke test `python main.py -h`.
- Cada transformación nueva debe tener tests en `tests/test_transformer.py` con casos en español (tildes, `€`, `dd/mm/aaaa`, teléfonos con `+34`).

## Seguridad y decisiones ya tomadas

- **CSV formula injection mitigada**: `exporter.write_csv` antepone `'` a celdas y cabeceras que empiezan por `=`, `+`, `-`, `@`, tab o CR, salvo números con signo y teléfonos (`-12.50`, `+34 600 111 222`). Se desactiva con `guard_formulas=False` (no hay flag de CLI). Excel muestra la comilla como texto; es el precio aceptado.
- `python-dateutil` está declarado en `pyproject.toml` y `requirements.txt`.
- Teléfonos: `--phone-strict` valida con `python-phonenumbers` según `--phone-region`/`--phone-country`. Sin el flag, se usan las reglas por dígitos de siempre, para que las entregas anteriores no cambien.
- Emails: `--email-strict` valida con `email-validator` (`check_deliverability=False`, sin DNS) y exige TLD de 2+ caracteres. Sin el flag, se usa el regex de siempre.
- `fix_dates` usa `dayfirst=False` por defecto, igual que `--date-order mdy`.
- `_output_stem` garantiza nombres únicos sin distinguir mayúsculas.

## Deuda técnica pendiente

1. **`_check_package` cuenta filas crudas** (antes de limpiar y deduplicar) y ficheros antes del merge. Es conservador, pero el mensaje debe seguir diciéndolo.
2. **Sin tests todavía** para `_overwrite_and_delete` ni para el comportamiento de `cmd_run` ante columnas desalineadas en modo no-merge.
3. **Números de Excel de la carga**: `loader._load_excel` lee celdas numéricas con `dtype=str`; no se ha verificado con un `.xlsx` real que IDs de 16–20 dígitos conserven todos sus dígitos.

## Cómo añadir una flag nueva

Ver la skill `build-feature` en `../.claude/skills/build-feature/SKILL.md`.
