# Open World Repo

An open archive of the world's written heritage, from east to west and north to south, with a catalog that connects the archives that hold it. One work, one permanent ID, every known edition.

This first release holds 2,270 works in 3,417 editions: Greek and Latin literature with English translations, and Sanskrit and early Hindi works. 3,282 editions are stored here in full; the other 135 are listed with a link. Every edition has a size and a SHA-256 checksum.

Other regions follow, one archive at a time. Works of the Islamic world have their own archive, [Open Islamic Repo](https://openislamicrepo.com), and are not copied here.

This is an independent project. It is not affiliated with any archive listed here.

## Get the data

Each [release](https://github.com/openworldrepo/openworldrepo/releases) carries these files:

| File | Content |
| :--- | :--- |
| `index.json` | All work records in one file |
| `sources.json` | Registry of upstream archives |
| `catalog.sqlite` | The same records with a full-text search table |
| `SHA256SUMS` | Checksums of the files above |

The latest catalog is always at:

```text
https://github.com/openworldrepo/openworldrepo/releases/latest/download/index.json
```

`catalog.sqlite` stores search text in a folded form: lower case, no accents or other marks. Fold a query the same way before matching; `fold()` in `.github/scripts/catalog.py` is the reference.

## Structure

```text
catalog/
  works/000/owr-000001.json ...  one file per work, a folder for every thousand
  sources.json                   upstream archives and their licence status
  schema/                        JSON Schemas for both
text/
  perseus/  first1kgreek/        full texts, a folder for each author
  sarit/
media/
  pdf/  images/  audio/  video/  ready, no files yet
.github/                         release workflow and its script
```

Texts keep the file names of their archive and are stored byte for byte, so they can be cited and compared. They take about 1 GB. To work on the catalog without downloading them:

```text
git clone --filter=blob:none --sparse https://github.com/openworldrepo/openworldrepo
cd openworldrepo
git sparse-checkout set catalog .github
```

## Work records

| Field | Meaning |
| :--- | :--- |
| `id` | Permanent identifier, such as `owr-000001`. Never reused or changed. |
| `slug` | Readable name: `<author>-<title>`. It may be corrected later, so do not use it as a key. |
| `title`, `author` | `canonical` plus names by language code |
| `author_dates` | Life dates as written in the author records of the Perseus Catalog, or `null` |
| `author_century` | Century of the author or the work, approximate. Negative numbers are BCE; `null` means unknown or disputed. |
| `category`, `region` | One value each from the lists in the schema. `region` is where the tradition of the work belongs. |
| `relations` | Links to other works: `commentary_on`, `abridgement_of`, `translation_of`, `selection_from`, `based_on` |
| `generated` | `true` when the record was compiled in bulk and nobody has checked it one by one yet |
| `sources` | Editions of the work |

Each entry in `sources` keeps the upstream ID, version and URL unchanged, and states:

| Field | Meaning |
| :--- | :--- |
| `role` | `primary` for the main edition in the original language, otherwise `secondary` |
| `editor`, `publisher`, `publication_year` | Details of the printed edition as given in the file, `null` when not recorded. For a translation, `editor` may be the translator. |
| `edition_note` | The archive's own description of the edition |
| `path` | Where the file is in this repository, `null` when it is only linked |
| `external_url` | Its address at the archive, fixed to one version |
| `size_bytes`, `checksum_sha256` | For checking a download |
| `license` | Licence stated by the archive for that edition |
| `commercial_use`, `redistribution` | `true`, `false` or `"unknown"` |

Categories, centuries and regions are estimates made for this catalog. An archive may attribute a work to an author whose authorship scholars dispute; the catalog follows the archive and takes no position. Corrections are welcome.

## Sources

| ID | Archive | Status | Licence |
| :--- | :--- | :--- | :--- |
| `perseus` | [Perseus Digital Library](https://www.perseus.tufts.edu), Greek and Latin | Active | CC BY-SA 4.0 |
| `first1kgreek` | [First Thousand Years of Greek](https://opengreekandlatin.github.io/First1KGreek/) | Active | CC BY-SA 4.0, one text CC BY-SA 3.0 |
| `sarit` | [SARIT](https://sarit.indology.info), Sanskrit and other Indic texts | Active | CC BY-SA 3.0, CC BY-SA 4.0 or MIT, as stated in each file |
| `openworldrepo` | Editions prepared by this project | Planned | Per item |

A file is stored here only when its archive allows redistribution. Texts taken from a printed edition of 1964 or later are only linked, because rights in the printed edition may still exist.

## Contributing

1. Add the archive to `catalog/sources.json` if it is new.
2. Create `catalog/works/NNN/owr-NNNNNN.json` with the next free number, or add an entry to `sources` in an existing record. Check first that the work is not already listed; a commentary is a separate work linked through `relations`.
3. Set `path`, `size_bytes` and `checksum_sha256` for a text that may be stored here. The release workflow copies it from its archive. A text may be up to 95 MB.
4. Use UTF-8.

To check your change:

```text
pip install jsonschema
python .github/scripts/catalog.py validate
```

## Licence

The catalog records and schemas are released under [CC BY 4.0](LICENSE).

**The works themselves are not covered by that licence.** Each edition keeps the terms given in its own `license` field. Most are under CC BY-SA: credit is required, and adaptations must be shared under the same licence.

If you hold the rights to a text here and object to it, open an [issue](https://github.com/openworldrepo/openworldrepo/issues).
