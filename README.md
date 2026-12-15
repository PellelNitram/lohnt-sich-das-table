# Lohnt sich das? – Tabelle

A public, community-sourced salary table (profession, gross and net monthly income) with an open static JSON API. Inspired by the "Lohnt sich das?" video format.

```
Google Form ──▶ Google Sheet ──▶ (manual: fill `approved`) ──▶ GitHub Actions ──▶ GitHub Pages
                                                              daily + on demand    static site + /api/v1/
```

## How it works

1. People submit via a Google Form; answers land in a Google Sheet.
2. Every few weeks, the maintainer reviews new rows and enters a date in the `approved` column. **Rows without a valid, non-future date are never rendered** – this keeps bot submissions off the site.
3. A GitHub Actions workflow runs daily at 03:00 UTC (and on demand) and builds `dist/` with `scripts/build_site.py` from the sheet's published CSV, then deploys to GitHub Pages.
4. Only whitelisted fields are published. The submission timestamp and any other form columns (e.g. e-mail) are dropped.

## Local development

```sh
make          # list targets
make serve    # build from data/sample.csv (fake data) and serve on http://localhost:8000
make test
```

To build from the real sheet locally, put `SHEET_CSV_URL=...` (and optionally `FORM_URL`, `FEEDBACK_FORM_URL`, `KOFI_URL`, `BLOG_URL`, `ABOUT_VIDEO_URL`, `GOATCOUNTER_URL`, `IMPRESSUM_EMAIL`, `IMPRESSUM_ADDRESS`, `SITE_URL`) in a git-ignored `.env` and run `make serve-live`. The script reads `.env` itself, so no quoting is needed; real environment variables take precedence.

**Local and CI run the same commands.** The workflow runs `make test` and `make build-live`, nothing else. Locally, the same commands read `.env` instead of GitHub's secrets. If CI breaks, reproduce it with `make test && make build-live`.

## Sheet format

The first row must contain these headers. They are the question titles of the Google Form, plus the timestamp column Forms adds and the manually added `approved` column (extra columns are ignored, matching ignores case):

`Zeitstempel`, `Video Link`, `Veröffentlichungsdatum des Videos`, `Beruf`, `Brutto pro Monat (€)`, `Beleg-Link Brutto`, `Netto pro Monat (€)`, `Beleg-Link Netto`, `approved`

If you reword a question in the Form, update `SHEET_COLUMNS` in `scripts/build_site.py` too, otherwise the build fails.
`approved` takes `YYYY-MM-DD` or `DD.MM.YYYY`. Numbers may be written `3500`, `3.500` or `3.500,50`.

Video link, video date and job title are required; at least one income is required; proof links are optional. Invalid approved rows (e.g. net above gross, non-YouTube video, `http://` or other non-https links; links without a scheme get `https://` added) are skipped and listed as warnings in the build log.

## One-time setup

1. **Sheet**: File → Share → Publish to web → the answers tab → CSV. Copy the URL. Anyone with this link can read the sheet, so keep it out of the repo.
2. **Repo secrets/variables** (Settings → Secrets and variables → Actions):
   - secret `SHEET_CSV_URL` (required)
   - variables (all optional; each hides its feature when unset):
     - `FORM_URL`: submit button
     - `FEEDBACK_FORM_URL`: link to a free-text feedback form (top bar and footer)
     - `KOFI_URL`: Ko-fi support link ("Kaffee spendieren" in top bar and footer)
     - `BLOG_URL`: "Gebaut von Martin Lellep" link in the footer (set to the site root, e.g. `https://lellep.xyz/`) (with UTM tags)
     - `ABOUT_VIDEO_URL`: YouTube link shown as "Projekt Video" in the top bar
     - `GOATCOUNTER_URL`: visitor counter, e.g. `https://<name>.goatcounter.com/count`
     - `IMPRESSUM_EMAIL`: contact address in the Impressum popup (kept out of git on purpose; without it the popup has no contact and the build warns)
     - `IMPRESSUM_ADDRESS`: postal address in the Impressum popup; defaults to "Anschrift folgt später"
     - `SITE_URL`: absolute site URL for the sitemap and Open Graph tags; defaults to the domain in `CNAME`
3. **Pages**: Settings → Pages → Source: *GitHub Actions*.
4. **Custom domain**: add a file named `CNAME` containing only the domain (e.g. `example.org`) to the repo root, create the DNS `CNAME` record pointing to `<user>.github.io`, then enable *Enforce HTTPS* in Pages settings. The build copies `CNAME` into `dist/`.

## Analytics

Set `GOATCOUNTER_URL` to switch on [GoatCounter](https://www.goatcounter.com/): page views plus the events below (`src/static/analytics.js`). Without it, no tracking script is included. The "Datenschutz" popup then describes it.

| Event | Meaning |
|---|---|
| `submit-entry`, `project-video`, `blog`, `license`, `home`, `impressum-mail` | link clicks |
| `feedback/…`, `kofi/…`, `channel/…` | link clicks, by position on the page |
| `video/<job>`, `proof-gross/<job>`, `proof-net/<job>` | video and proof links in the table |
| `sort/<column>`, `table-expand`, `table-collapse` | table controls |
| `search/<term>`, `search-no-result/<term>` | searches with and without hits, counted after typing pauses; the term is cut to 40 characters |
| `prompt-open`, `prompt-copy`, `prompt-close`, `method-open`, `method-close`, `impressum-open`, `impressum-close`, `privacy-open`, `privacy-close` | popups |
| `api/data.json`, `api/schema.json` | clicks on the API links (direct API requests cannot be counted) |
| `charts-seen` | the charts were scrolled into view |

New links and buttons need a `data-track` attribute; a test enforces this. GoatCounter counts repeats within one visit once and ignores `localhost`.

## API

Data version 1. Defined in [schema/schema.json](schema/schema.json), documented in [docs/api.md](docs/api.md). Endpoints: `/api/v1/data.json`, `/api/v1/schema.json`.

## License

- **Code**: [MIT](LICENSE).
- **Data** served by the API and shown on the site: [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). Attribute it as "Lohnt sich das als Tabelle" with a link to the site. This does not cover the linked videos and proof pages.

## Layout

```
scripts/build_site.py   build pipeline (stdlib only)
src/                    page template and static assets (incl. og-image.png for link previews)
schema/schema.json      JSON Schema incl. the data version (source of truth for the API)
data/sample.csv         fake data for local builds
tests/                  unit tests (approval gate, validation, escaping, API shape)
docs/api.md             API documentation
.github/workflows/      daily build + deploy
```
