# Open World Repo

An open archive of the world's written heritage, from east to west and north to south, with a catalog that connects the archives that hold it. One work, one permanent ID, every known edition with an ID of its own.

13,348 works in 14,813 editions so far: Greek, Latin and Sanskrit literature, many works with an English translation; Chinese literature in more than 5,000 works, from the classics and the histories to the Daoist canon; volumes of the Tibetan canon; Syriac, Coptic and Ethiopic works; 2,265 literary papyri, from Homer and the Psalms to medical notes and charms; and novels and plays of Europe in some twenty languages. 14,269 editions are stored in full, here or in [text-east-asia](https://github.com/openworldrepo/text-east-asia); the other 544 are listed with a link. Every edition has a size and a SHA-256 checksum.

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

The whole archive is also on Hugging Face, texts and latest release included: [openworldrepo](https://huggingface.co/datasets/openworldrepo/openworldrepo) and [text-east-asia](https://huggingface.co/datasets/openworldrepo/text-east-asia). They are copies, brought up to date after every release, with a list of all files and their checksums in `FILES.tsv`.

`catalog.sqlite` stores search text in a folded form: lower case, no accents or other marks. Fold a query the same way before matching; `fold()` in `.github/scripts/catalog.py` is the reference.

## Structure

```text
catalog/
  works/000/owr-000001.json ...  one file per work, a folder for every thousand
  sources.json                   upstream archives and their licence status
  schema/                        JSON Schemas for both
text/
  perseus/  first1kgreek/        full texts, a folder for each archive
  sarit/    kanripo/  ...
media/
  pdf/  images/  audio/  video/  ready, no files yet
.github/                         release workflow and its scripts
```

Texts keep the file names of their archive and are stored byte for byte, so they can be cited and compared. They take about 3 GB, and the larger archives have a repository of their own, such as [text-east-asia](https://github.com/openworldrepo/text-east-asia). To work on the catalog without downloading them:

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
| `author_dates` | Life dates as the archive gives them, or the dynasty when only that is known, or `null` |
| `author_century` | Century of the author or the work, approximate. Negative numbers are BCE; `null` means unknown or disputed. |
| `category`, `region` | One value each from the lists in the schema. `region` is where the tradition of the work belongs: `mediterranean`, `near-east`, `africa`, `europe`, `central-asia`, `south-asia` or `east-asia`. |
| `relations` | Links to other works: `commentary_on`, `abridgement_of`, `translation_of`, `selection_from`, `based_on` |
| `generated` | `true` when the record was compiled in bulk and nobody has checked it one by one yet |
| `sources` | Editions of the work |

Each entry in `sources` keeps the upstream ID, version and URL unchanged, and states:

| Field | Meaning |
| :--- | :--- |
| `id` | Permanent identifier of the edition, such as `owr-000001.grc.1`: the work, the language, and the number of the edition in that language. A corrected version of the same edition keeps it. The number says nothing about quality and is never given to another edition. |
| `role` | `primary` for the main edition in the original language, otherwise `secondary` |
| `editor`, `publisher`, `publication_year` | Details of the printed edition as given in the file, `null` when not recorded. For a translation, `editor` may be the translator. |
| `edition_note` | The archive's own description of the edition |
| `path` | Where the file is in the repository, `null` when it is only linked |
| `repository` | The repository that holds `path`, such as `openworldrepo/text-east-asia`. When the field is absent, it is this one. |
| `external_url` | Its address at the archive, fixed to one version |
| `parts` | File names of an edition in several files, in order. `path` and `external_url` are then their folder, and a name may have a folder of its own, such as `60/60257.xml`. |
| `format` | `TEI` (XML), `Mandoku` (Chinese texts of Kanripo) or `Esukhia` (Tibetan volumes). The last two are plain text with marks for pages and variants. |
| `size_bytes`, `checksum_sha256` | For checking a download. Several files are joined in the order of `parts` with the bytes `0A 1E 0A` between them; both are those of the whole. |
| `license` | Licence stated by the archive for that edition |
| `commercial_use`, `redistribution` | `true`, `false` or `"unknown"` |

Categories, centuries and regions are estimates made for this catalog. An archive may attribute a work to an author whose authorship scholars dispute; the catalog follows the archive and takes no position. Corrections are welcome.

## Sources

| ID | Archive | Status | Licence |
| :--- | :--- | :--- | :--- |
| `perseus` | [Perseus Digital Library](https://www.perseus.tufts.edu), Greek and Latin | Active | CC BY-SA 4.0 |
| `first1kgreek` | [First Thousand Years of Greek](https://opengreekandlatin.github.io/First1KGreek/) | Active | CC BY-SA 4.0, one text CC BY-SA 3.0 |
| `sarit` | [SARIT](https://sarit.indology.info), Sanskrit and other Indic texts | Active | CC BY-SA 3.0, CC BY-SA 4.0 or MIT, as stated in each file |
| `kanripo` | [Kanripo](https://www.kanripo.org), Chinese classics | Active | CC BY-SA 4.0 |
| `esukhia` | [Esukhia: Derge Kangyur](https://github.com/Esukhia/derge-kangyur), Tibetan canon | Active | Public domain |
| `syriac` | [Digital Syriac Corpus](https://syriaccorpus.org) | Active | CC BY 4.0 |
| `betamasaheft` | [Beta maṣāḥǝft](https://betamasaheft.eu), Ethiopia and Eritrea | Active | CC BY-SA 4.0 |
| `coptic` | [Coptic Scriptorium](https://copticscriptorium.org) | Active | CC BY 4.0 |
| `eltec` | [ELTeC](https://www.distant-reading.net/eltec/), European novels of 1840 to 1920 | Active | CC BY 4.0 |
| `dracor` | [DraCor](https://dracor.org), European plays | Active | Per file: CC0, CC BY, CC BY-SA or public domain. The French plays are CC BY-NC-SA 4.0, Shakespeare is CC BY-NC 3.0. |
| `papyri` | [Papyri.info](https://papyri.info), literary papyri (DCLP) | Active | CC BY 3.0 |
| `openworldrepo` | Editions prepared by this project | Planned | Per item |

The papyri of one work form one edition with many parts, in the order of the text where it is known: those that may be stored here in one, those that are linked in another. Papyri whose work nobody has identified are gathered by subject, such as `Medical papyri`.

The works of Kanripo added in bulk have their title in Chinese characters and in pinyin, one syllable at a time, made by a program. Chinese authors whose names are written alike in pinyin are told apart by the characters: `Wang Zhi (王質)`. Titles of the Buddhist canon are left out until their archive allows commercial use.

A file is stored here only when its archive allows redistribution; archives without a licence statement are left out. Texts taken from a printed edition of 1964 or later are only linked, because rights in the printed edition may still exist.

## Contributing

1. Add the archive to `catalog/sources.json` if it is new.
2. Create `catalog/works/NNN/owr-NNNNNN.json` with the next free number, or add an entry to `sources` in an existing record. A new edition gets the next free number of its language in `id`. Check first that the work is not already listed; a commentary is a separate work linked through `relations`.
3. Set `path`, `size_bytes` and `checksum_sha256` for a text that may be stored here. The release workflow copies it from its archive. For a text of another repository, set `repository` too; the workflow of that repository copies it. A text may be up to 95 MB.
4. Use UTF-8.

To check your change:

```text
pip install jsonschema
python .github/scripts/catalog.py validate
```

## Licence

The catalog records and schemas are released under [CC BY 4.0](LICENSE).

**The works themselves are not covered by that licence.** Each edition keeps the terms given in its own `license` field. Most ask for credit, and those under CC BY-SA also ask that adaptations are shared under the same licence. 1,977 plays in French and English may not be used commercially; their `commercial_use` is `false`.

If you hold the rights to a text here and object to it, open an [issue](https://github.com/openworldrepo/openworldrepo/issues).
