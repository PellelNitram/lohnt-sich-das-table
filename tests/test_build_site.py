import json
import os
import re
import sys
import tempfile
import unittest
from unittest import mock
from datetime import date, datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import build_site as b  # noqa: E402

TODAY = date(2026, 11, 23)
HEADER = ",".join(b.SHEET_COLUMNS)


def sheet(*rows: str) -> str:
    return "\n".join([HEADER, *rows]) + "\n"


def line(profession="Koch", gross="3000", net="2000", approved="2026-02-01", video="https://youtu.be/abc",
         video_date="2026-01-15", gproof="", nproof="", submitted="2026-01-01"):
    """One sheet row in SHEET_COLUMNS order."""
    return ",".join([submitted, video, video_date, profession, gross, gproof, net, nproof, approved])


class ApprovalGate(unittest.TestCase):
    def test_row_without_approval_date_is_never_published(self):
        entries, stats = b.load_entries(sheet(line("Bot", "100", "90", approved="")), TODAY)
        self.assertEqual(entries, [])
        self.assertEqual(stats["unapproved"], 1)

    def test_garbage_in_approved_column_is_not_published(self):
        for bad in ("yes", "TRUE", "x", "2026-13-40", "2099-01-01"):
            entries, stats = b.load_entries(sheet(line("Bot", "100", "90", approved=bad)), TODAY)
            self.assertEqual(entries, [], bad)
            self.assertEqual(stats["invalid"], 1, bad)

    def test_id_ignores_the_submission_time_and_merges_repeat_submissions(self):
        rows = [line(submitted="01.01.2026 10:00:00"), line(submitted="05.03.2026 18:30:12")]
        entries, stats = b.load_entries(sheet(*rows), TODAY)
        self.assertEqual((len(entries), stats["duplicate"]), (1, 1))

    def test_approved_row_is_published(self):
        entries, _ = b.load_entries(sheet(line("Elektriker", "3000", "2100")), TODAY)
        self.assertEqual([e.profession for e in entries], ["Elektriker"])
        self.assertEqual(len(entries), 1)

    def test_german_date_format_is_accepted(self):
        entries, _ = b.load_entries(sheet(line("Elektriker", "3000", "2100", approved="01.02.2026")), TODAY)
        self.assertEqual(len(entries), 1)


class Validation(unittest.TestCase):
    def parse(self, **overrides):
        row = {
            "submitted_at": "t",
            "video_url": "https://youtu.be/abc",
            "video_date": "2026-10-01",
            "profession": "Koch",
            "gross_monthly_income_eur": "3000",
            "net_monthly_income_eur": "2000",
            "gross_income_proof_url": "",
            "net_income_proof_url": "",
            "approved": "2026-11-01",
        }
        row.update(overrides)
        return b.parse_row(row, TODAY)

    def test_numbers(self):
        self.assertEqual(b.parse_number("3.500,50"), 3500.5)
        self.assertEqual(b.parse_number("3.500"), 3500)
        self.assertEqual(b.parse_number("3500 €"), 3500)
        self.assertIsNone(b.parse_number(""))
        for bad in ("abc", "nan", "inf", "1e5", "-5", "0", "2000000"):
            with self.assertRaises(b.RowError, msg=bad):
                b.parse_number(bad)

    def test_requires_some_income(self):
        with self.assertRaises(b.RowError):
            self.parse(gross_monthly_income_eur="", net_monthly_income_eur="")

    def test_net_above_gross_rejected(self):
        with self.assertRaises(b.RowError):
            self.parse(net_monthly_income_eur="4000")

    def test_video_url_must_be_https_youtube(self):
        self.assertEqual(self.parse(video_url="https://youtu.be/abc").video_url, "https://youtu.be/abc")
        for bad in ("", "javascript:alert(1)", "http://youtu.be/abc", "https://evil.example/x",
                    "https://youtube.com.evil.example/x", "https://youtube.com@evil.example/x"):
            with self.assertRaises(b.RowError, msg=bad):
                self.parse(video_url=bad)

    def test_missing_scheme_is_completed_with_https(self):
        self.assertEqual(self.parse(video_url="youtube.com/watch?v=abc").video_url, "https://youtube.com/watch?v=abc")
        self.assertEqual(self.parse(video_url="www.youtube.com/watch?v=abc").video_url,
                         "https://www.youtube.com/watch?v=abc")
        self.assertEqual(self.parse(video_url=" youtu.be/abc ").video_url, "https://youtu.be/abc")
        self.assertEqual(self.parse(net_income_proof_url="example.com/p").net_income_proof_url, "https://example.com/p")
        self.assertEqual(self.parse(net_income_proof_url="example.com:8443/p").net_income_proof_url,
                         "https://example.com:8443/p")

    def test_other_schemes_are_never_upgraded(self):
        for bad in ("javascript:alert(1)", "data:text/html,x", "mailto:a@b.de", "http://youtu.be/abc",
                    "ftp://youtu.be/abc", "//youtu.be/abc", "JavaScript:alert(1)"):
            with self.assertRaises(b.RowError, msg=bad):
                self.parse(video_url=bad)
            with self.assertRaises(b.RowError, msg=bad):
                self.parse(net_income_proof_url=bad)

    def test_video_url_error_messages_name_the_problem(self):
        for value, expected in (("https://google.com", "YouTube"), ("http://youtu.be/a", "https://"),
                                ("https://u:p@youtu.be/a", "credentials"), ("youtu.be/a b", "spaces")):
            with self.assertRaises(b.RowError) as ctx:
                self.parse(video_url=value)
            self.assertIn(expected, str(ctx.exception), value)

    def test_video_date_required_and_not_in_future(self):
        self.assertEqual(self.parse(video_date="15.10.2026").video_date, date(2026, 10, 15))
        for bad in ("", "soon", "2030-01-01"):
            with self.assertRaises(b.RowError, msg=bad):
                self.parse(video_date=bad)

    def test_proof_urls(self):
        e = self.parse(gross_income_proof_url="https://example.com/p?x=1", net_income_proof_url="")
        self.assertEqual(e.gross_income_proof_url, "https://example.com/p?x=1")
        self.assertIsNone(e.net_income_proof_url)
        for bad in ("javascript:alert(1)", "http://example.com/p", "https://user:pw@example.com/p",
                    "https://example.com/a b", "ftp://example.com", "https://" + "a" * 600):
            with self.assertRaises(b.RowError, msg=bad):
                self.parse(net_income_proof_url=bad)

    def test_profession_is_cleaned_and_limited(self):
        self.assertEqual(self.parse(profession="  Koch \n  Chef ").profession, "Koch Chef")
        with self.assertRaises(b.RowError):
            self.parse(profession="x" * 81)

    def test_missing_column_aborts_build(self):
        with self.assertRaises(SystemExit):
            b.load_entries("profession,approved\nKoch,2026-01-01\n", TODAY)

    def test_extra_columns_are_never_published(self):
        text = HEADER + ",email\n" + line("Koch") + ",secret@example.com\n"
        entries, _ = b.load_entries(text, TODAY)
        self.assertNotIn("secret@example.com", json.dumps(b.build_payload(entries, datetime.now(timezone.utc))))


class DotEnv(unittest.TestCase):
    def load(self, text: str) -> dict:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / ".env"
            path.write_text(text, encoding="utf-8")
            return b.load_dotenv(path)

    def test_url_with_ampersands_unquoted_and_quoted(self):
        url = "https://example.com/pub?gid=1&single=true&output=csv"
        self.assertEqual(self.load(f"SHEET_CSV_URL={url}\n")["SHEET_CSV_URL"], url)
        self.assertEqual(self.load(f"SHEET_CSV_URL='{url}'\n")["SHEET_CSV_URL"], url)
        self.assertEqual(self.load(f'SHEET_CSV_URL="{url}"\n')["SHEET_CSV_URL"], url)

    def test_comments_blank_lines_and_export(self):
        self.assertEqual(self.load("# c\n\nexport A=1\nB = 2\nnoequals\n"), {"A": "1", "B": "2"})

    def test_missing_file(self):
        self.assertEqual(b.load_dotenv(Path("/nonexistent/.env")), {})


class Seo(unittest.TestCase):
    def setUp(self):
        self._env = dict(os.environ)
        for k in b.ENV_VARS:
            os.environ.pop(k, None)

    def tearDown(self):
        os.environ.clear()
        os.environ.update(self._env)

    def test_site_url_from_env_and_cname(self):
        os.environ["SITE_URL"] = "https://example.org/"
        self.assertEqual(b.site_url(), "https://example.org")
        os.environ["SITE_URL"] = "http://example.org"  # not https -> ignored
        expected = (ROOT / "CNAME").read_text().strip() if (ROOT / "CNAME").exists() else None
        self.assertEqual(b.site_url(), f"https://{expected}" if expected else "")

    def test_meta_tags_with_and_without_base(self):
        with_base = b.render_meta_tags("https://example.org")
        for needle in ('property="og:image" content="https://example.org/og-image.png"',
                       'property="og:url" content="https://example.org/"',
                       'rel="canonical" href="https://example.org/"', "summary_large_image"):
            self.assertIn(needle, with_base)
        without = b.render_meta_tags("")
        self.assertNotIn("og:image", without)
        self.assertIn('name="twitter:card" content="summary"', without)

    def test_robots_and_sitemap(self):
        self.assertIn("Sitemap: https://example.org/sitemap.xml", b.render_robots("https://example.org"))
        self.assertNotIn("Sitemap", b.render_robots(""))
        xml = b.render_sitemap("https://example.org", date(2026, 11, 23))
        self.assertIn("<loc>https://example.org/</loc>", xml)
        self.assertIn("<lastmod>2026-11-23</lastmod>", xml)

    def test_about_video_url_and_section(self):
        self.assertEqual(b._about_video_url(""), "")
        url = b._about_video_url("youtu.be/abc")
        self.assertEqual(url, "https://youtu.be/abc")
        self.assertIn("Projekt Video", b._header_actions(url, "", ""))
        self.assertEqual(b._header_actions("", "", ""), "")
        for bad in ("https://evil.example/x", "javascript:alert(1)", "http://youtu.be/a"):
            self.assertEqual(b._about_video_url(bad), "", bad)

    def test_feedback_and_kofi_links(self):
        now = datetime.now(timezone.utc)
        page = b.render_index([], now, sample=False)
        os.environ["FEEDBACK_FORM_URL"] = "https://forms.gle/feedback"
        os.environ["KOFI_URL"] = "https://ko-fi.com/someone"
        page = b.render_index([], now, sample=False)
        self.assertNotIn('id="feedback"', page)  # only top bar and footer
        self.assertEqual(page.count('href="https://forms.gle/feedback"'), 2)  # top bar + footer
        self.assertEqual(page.count('href="https://ko-fi.com/someone"'), 2)
        os.environ["KOFI_URL"] = "javascript:alert(1)"
        self.assertNotIn("javascript:", b.render_index([], now, sample=False))

    def test_with_utm(self):
        out = b.with_utm("https://lellep.xyz/blog/", "header")
        self.assertEqual(out, "https://lellep.xyz/blog/?utm_source=lohntsichdas&utm_medium=referral"
                              "&utm_campaign=salary-table&utm_content=header")
        self.assertIn("?a=1&utm_source=", b.with_utm("https://x.org/p?a=1", "footer"))
        self.assertTrue(b.with_utm("https://x.org/p#top", "footer").endswith("#top"))
        custom = "https://x.org/p?utm_source=mine"
        self.assertEqual(b.with_utm(custom, "header"), custom)

    def test_blog_is_only_linked_in_the_footer(self):
        os.environ["BLOG_URL"] = "https://blog.example.org/"
        page = b.render_index([], datetime.now(timezone.utc), sample=False)
        self.assertEqual(page.count("Gebaut von Martin Lellep</a>"), 1)
        self.assertGreater(page.index("Gebaut von Martin Lellep</a>"), page.index('<footer'))
        self.assertIn("utm_source=lohntsichdas&amp;utm_medium=referral", page)  # HTML-escaped
        self.assertIn("utm_content=footer", page)

    def test_page_has_optional_links_only_when_configured(self):
        now = datetime.now(timezone.utc)
        page = b.render_index([], now, sample=False)
        for absent in ("Gebaut von Martin Lellep", "Projekt Video", "Kaffee spendieren", 'class="nav-actions"'):
            self.assertNotIn(absent, page)
        os.environ["ABOUT_VIDEO_URL"] = "https://youtu.be/abc"
        os.environ["KOFI_URL"] = "https://ko-fi.com/someone"
        page = b.render_index([], now, sample=False)
        header = page[:page.index("</header>")]
        self.assertIn("Projekt Video", header)
        self.assertIn("Kaffee spendieren", header)

    def test_page_does_not_show_the_number_of_entries(self):
        entries_page = b.render_index([], datetime.now(timezone.utc), sample=False)
        self.assertNotRegex(entries_page, r"\d+ (Einträge|Gehälter)")
        self.assertNotIn("${rows.length}", (ROOT / "src" / "static" / "app.js").read_text())

    def test_build_writes_robots_sitemap_and_og_image(self):
        os.environ["SITE_URL"] = "https://example.org"
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "dist"
            b.build(str(ROOT / "data" / "sample.csv"), out, sample=True)
            self.assertIn("Sitemap: https://example.org/sitemap.xml", (out / "robots.txt").read_text())
            self.assertIn("<loc>https://example.org/</loc>", (out / "sitemap.xml").read_text())
            self.assertTrue((out / "og-image.png").read_bytes().startswith(b"\x89PNG"))
            self.assertIn('og:image" content="https://example.org/og-image.png"', (out / "index.html").read_text())


class Analytics(unittest.TestCase):
    URLS = ("FORM_URL", "FEEDBACK_FORM_URL", "KOFI_URL", "BLOG_URL", "ABOUT_VIDEO_URL")

    def render(self, **env):
        with mock.patch.dict(os.environ, env, clear=True):
            entries, _ = b.load_entries(sheet(line(gproof="https://example.org/p")), TODAY)
            return b.render_index(entries, datetime.now(timezone.utc), sample=False)

    def test_scripts_and_notice_only_when_configured(self):
        off = self.render()
        for absent in ("gc.zgo.at", "/analytics.js", "GoatCounter"):
            self.assertNotIn(absent, off)
        on = self.render(GOATCOUNTER_URL="https://x.goatcounter.com/count")
        self.assertIn('data-goatcounter="https://x.goatcounter.com/count"', on)
        self.assertLess(on.index('src="/app.js"'), on.index('src="/analytics.js"'))
        self.assertIn("GoatCounter", on[on.index('<dialog id="privacy-dialog"'):])
        self.assertIn("außer dem Zähler von GoatCounter", on)
        self.assertNotIn("außer dem Zähler", off)

    def test_every_link_and_button_has_an_event_name(self):
        page = self.render(**{name: "https://youtu.be/x" for name in self.URLS})
        tags = re.findall(r"<(?:a|button) [^>]*>", page)
        self.assertEqual([t for t in tags if not re.search(r'data-track="[^"]+"', t)], [])
        for name in ("video/", "proof-gross/", "submit-entry", "project-video"):
            self.assertIn(f'data-track="{name}', page)


class Charts(unittest.TestCase):
    def test_chart_data_is_minimal_and_safe_to_embed(self):
        entries, _ = b.load_entries(sheet(line("</script><b>&x", "3000", "2000"), line("Koch", "", "1800")), TODAY)
        text = b.chart_data_json(entries)
        self.assertNotIn("<", text)
        self.assertNotIn(">", text)
        self.assertNotIn("&", text)
        data = json.loads(text)
        self.assertEqual({tuple(sorted(d)) for d in data}, {("g", "n", "p")})
        self.assertIn({"p": "</script><b>&x", "g": 3000, "n": 2000}, data)
        self.assertIn({"p": "Koch", "g": None, "n": 1800}, data)

    def test_page_contains_chart_containers_and_data(self):
        page = b.render_index([], datetime.now(timezone.utc), sample=False)
        for needle in ('id="hist-gross"', 'id="hist-net"', 'id="scatter"', 'id="chart-data">[]<', "/charts.js"):
            self.assertIn(needle, page)


class PageCopy(unittest.TestCase):
    def test_headline_subline_and_disclaimer(self):
        page = b.render_index([], datetime.now(timezone.utc), sample=False)
        self.assertIn('href="https://www.youtube.com/@Lohntsichdas" target="_blank" rel="noopener">Lohnt Sich Das</a><br>als Tabelle</h1>', page)
        self.assertIn('aus <a data-track="channel/intro" href="https://www.youtube.com/@Lohntsichdas" target="_blank" rel="noopener">BR\'s Lohnt Sich Das</a> Videos', page)
        self.assertIn("als übersichtliche Tabelle mit Auswertungen, für dich und auch deinen KI-Agenten</p>", page)
        self.assertIn("nicht mit dem Bayerischen Rundfunk verbunden", page)

    def test_prompt_opens_in_a_dialog_instead_of_a_page_section(self):
        page = b.render_index([], datetime.now(timezone.utc), sample=False)
        self.assertEqual(page.count("data-open-prompt"), 1)
        dialog = page[page.index('<dialog id="prompt-dialog"'):page.index("</dialog>")]
        self.assertIn('<pre id="agent-prompt"', dialog)
        self.assertIn("data-copy-prompt", dialog)
        self.assertNotRegex(page, r"(?<!KI-)Agent(en)?\b")

    def test_method_is_a_footer_popup_with_five_points(self):
        page = b.render_index([], datetime.now(timezone.utc), sample=False)
        self.assertNotIn('id="methode"', page)
        self.assertIn('data-open="method-dialog"', page[page.index("<footer"):page.index("</footer>")])
        start = page.index('<dialog id="method-dialog"')
        dialog = page[start:page.index("</dialog>", start)]
        self.assertEqual(dialog.count("<li>"), 5)

    def test_impressum_and_privacy_are_footer_popups(self):
        old = {k: os.environ.pop(k, None) for k in ("IMPRESSUM_EMAIL", "IMPRESSUM_ADDRESS")}
        try:
            bare = b.render_index([], datetime.now(timezone.utc), sample=False)
            os.environ["IMPRESSUM_EMAIL"] = "me@example.org"
            os.environ["IMPRESSUM_ADDRESS"] = "Musterweg 1<br>12345 Ort"
            full = b.render_index([], datetime.now(timezone.utc), sample=False)
        finally:
            for k, v in old.items():
                if v is not None:
                    os.environ[k] = v
                else:
                    os.environ.pop(k, None)
        footer = full[full.index("<footer"):full.index("</footer>")]
        for dialog_id in ("impressum-dialog", "privacy-dialog"):
            self.assertIn(f'data-open="{dialog_id}"', footer)
            self.assertIn(f'<dialog id="{dialog_id}"', full)
        self.assertIn("Martin Lellep", full)
        self.assertIn("Anschrift folgt später", bare)
        self.assertNotIn("mailto:", bare)
        self.assertIn('href="mailto:me@example.org"', full)
        self.assertIn("Musterweg 1&lt;br&gt;12345 Ort", full)  # escaped, never raw HTML

    def test_every_link_leaving_the_page_opens_a_new_tab(self):
        env = dict(os.environ)
        try:
            for name in ("FORM_URL", "FEEDBACK_FORM_URL", "KOFI_URL", "BLOG_URL", "ABOUT_VIDEO_URL"):
                os.environ[name] = "https://example.org/x"
            entries, _ = b.load_entries(sheet(line(gproof="https://example.org/p")), TODAY)
            page = b.render_index(entries, datetime.now(timezone.utc), sample=False)
        finally:
            os.environ.clear()
            os.environ.update(env)
        links = re.findall(r"<a [^>]*>", page)
        same_tab = [a for a in links if 'target="_blank"' not in a]
        self.assertEqual([a for a in same_tab if not re.search(r'href="(/|#[a-z]*)"', a)], [])

    def test_agent_prompt_has_endpoints_and_every_field(self):
        text = b.agent_prompt("https://example.org")
        for name in ("data.json", "schema.json"):
            self.assertIn(f"https://example.org/api/v{b.SCHEMA_VERSION}/{name}", text)
        for name in b.FIELD_NAMES:
            self.assertIn(f"- {name}: ", text)


class Ci(unittest.TestCase):
    def test_workflow_forwards_every_env_var_the_build_reads(self):
        workflow = (ROOT / ".github" / "workflows" / "pages.yml").read_text()
        source = (ROOT / "scripts" / "build_site.py").read_text()
        read = set(re.findall(r'os\.environ\.get\("([A-Z_]+)"', source))
        self.assertEqual(read, set(b.ENV_VARS), "keep ENV_VARS in sync with os.environ.get calls")
        for name in b.ENV_VARS:
            self.assertRegex(workflow, rf"\n\s+{name}: \$\{{\{{ (vars|secrets)\.{name} \}}\}}", name)

    def test_workflow_only_calls_make(self):
        workflow = (ROOT / ".github" / "workflows" / "pages.yml").read_text()
        runs = re.findall(r"^\s+run: (.+)$", workflow, re.MULTILINE)
        self.assertEqual(runs, ["make test", "make build-live"])


class Output(unittest.TestCase):
    def test_html_is_escaped(self):
        entries, _ = b.load_entries(sheet(line('"<script>alert(1)</script>"')), TODAY)
        rows = b.render_rows(entries)
        self.assertNotIn("<script>", rows)
        self.assertIn("&lt;script&gt;", rows)

    def test_full_build_from_sample(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "dist"
            b.build(str(ROOT / "data" / "sample.csv"), out, sample=True)
            data = json.loads((out / "api/v1/data.json").read_text())
            self.assertEqual(data["count"], len(data["entries"]))
            self.assertEqual(sorted(p.name for p in (out / "api/v1").iterdir()), ["data.json", "schema.json"])
            self.assertEqual(data["count"], 4)  # 6 rows: 1 unapproved, 1 invalid
            for entry in data["entries"]:
                self.assertEqual(sorted(entry), sorted(b.FIELD_NAMES))
            self.assertEqual((out / "api/v1/schema.json").read_bytes(), b.SCHEMA_PATH.read_bytes())
            self.assertEqual([e["video_date"] for e in data["entries"]],
                             sorted((e["video_date"] for e in data["entries"]), reverse=True))
            self.assertTrue((out / "index.html").exists())
            self.assertNotIn("Noch nicht geprüft", (out / "index.html").read_text())

    def test_approval_date_never_reaches_the_output(self):
        with tempfile.TemporaryDirectory() as tmp:
            source = Path(tmp) / "sheet.csv"
            source.write_text(sheet(line(approved="2019-07-13")))
            out = Path(tmp) / "dist"
            b.build(str(source), out, sample=False)
            self.assertEqual(json.loads((out / "api/v1/data.json").read_text())["count"], 1)
            self.assertTrue((out / "sitemap.xml").exists())  # the sitemap is checked below too
            for path in out.rglob("*"):
                if path.is_file() and path.suffix != ".png":
                    text = path.read_text()
                    for leak in ("2019-07-13", "13.07.2019", "approved_at"):
                        self.assertNotIn(leak, text, path.name)

    def test_play_symbol_links_to_the_video_and_there_is_no_video_column(self):
        entries, _ = b.load_entries(sheet(line('Koch "A"', video="https://youtu.be/abc")), TODAY)
        table = b.render_rows(entries)
        self.assertIn('<td class="beruf">Koch &quot;A&quot;&nbsp;<a class="play" aria-label="Video ansehen: Koch &quot;A&quot;"', table)
        self.assertEqual(table.count("https://youtu.be/abc"), 1)
        self.assertEqual(table.count("<td"), 4)

    def test_table_starts_with_the_highest_net_income(self):
        entries, _ = b.load_entries(sheet(
            line("Mittel", "4000", "2500"), line("Ohne", "9000", ""), line("Hoch", "5000", "3500")), TODAY)
        table = b.render_rows(entries)
        self.assertEqual(re.findall(r'data-profession="([^"]+)"', table), ["hoch", "mittel", "ohne"])

    def test_schema_describes_the_v1_data_format(self):
        self.assertEqual(b.SCHEMA_VERSION, "1")
        self.assertEqual(b.FIELD_NAMES, [
            "id", "video_url", "video_date", "profession", "gross_monthly_income_eur",
            "net_monthly_income_eur", "gross_income_proof_url", "net_income_proof_url"])
        entry = b.SCHEMA["$defs"]["entry"]
        self.assertEqual(sorted(entry["required"]), sorted(b.FIELD_NAMES))
        self.assertFalse(entry["additionalProperties"])

    def test_api_docs_mention_every_field(self):
        docs = (ROOT / "docs" / "api.md").read_text()
        for name in b.FIELD_NAMES:
            self.assertIn(f"`{name}`", docs)


if __name__ == "__main__":
    unittest.main()
