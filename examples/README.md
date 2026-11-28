# Example files

Synthetic, deliberately messy contact exports for trying the tool and for the end-to-end tests. All names, emails (`example.com/.org/.net`) and phone numbers (`555`) are fictitious.

| File | What's wrong with it |
|---|---|
| `contacts_export_a.csv` | UTF-8, commas. Mixed name formats (`jane DOE`, `Smith, John`, `Dr. Maria de la Cruz`), an email with a trailing space and `mailto:`, an invalid email, phones in five formats, dates as `03/04/2024` / `March 7, 2024` / Excel serial `45000`, money as `"$1,250.00"` and `(15.00)`, an exact duplicate row |
| `contacts_export_b.csv` | **cp1252** encoding with **semicolons** (a typical European Excel export). Lower/upper-case headers, `€ 1.234,50` amounts, accents (`José Peña`), an empty row, `n/a` and `not a date` placeholders, and an email that duplicates one in file A with different case |

Try it:

```bash
python main.py new --client "Demo"
# copy both files into orders/<today>_demo/01_raw/
python main.py run --order demo --merge \
  --clean-emails Email --dedup-col Email --split-name "Full Name" \
  --fix-phones Phone --phone-country 1 --fix-dates "Signup Date" \
  --fix-currency "Lifetime Value" --summary
```

Nine raw rows become six clean ones. Customer IDs keep their leading zeros, and `delivery_report.md` explains every change.
