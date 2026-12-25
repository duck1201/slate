"""A interface de verdade: viewer.html no WebKit, fora da tela. Precisa de sessão gráfica (ou xvfb-run)."""

import gc
import json
import os
import sys
import tempfile
import time
import unittest
from datetime import UTC, datetime, timedelta
from pathlib import Path

os.environ.setdefault("WEBKIT_DISABLE_COMPOSITING_MODE", "1")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import gi

gi.require_version("Gtk", "3.0")
gi.require_version("WebKit2", "4.1")
from gi.repository import GLib, Gtk, WebKit2

import slate

gc.disable()  # como na janela: objeto do WebKit só pode ser coletado na thread principal


class ViewerTest(unittest.TestCase):
    width = 1280

    def setUp(self):
        self.addCleanup(gc.collect)
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.tmp = Path(folder.name)
        self.store = slate.Store(self.tmp / "acervo")
        self.server = slate.Server(self.store).start()
        self.addCleanup(self.server.stop)
        self.loop = GLib.MainLoop()

    def publish(self, title, body="", page_id=None, base=None, note=None):
        path = self.tmp / "p.html"
        path.write_text(f"<!doctype html><title>{title}</title>{body}", "utf-8")
        return self.store.publish(path, page_id=page_id, base=base, note=note)[0]["id"]

    def open(self, page_id=""):
        self.window = Gtk.OffscreenWindow()
        self.window.set_default_size(self.width, 820)
        self.view = WebKit2.WebView(web_context=WebKit2.WebContext.new_ephemeral())
        self.view.get_settings().set_hardware_acceleration_policy(WebKit2.HardwareAccelerationPolicy.NEVER)
        self.window.add(self.view)
        self.window.show_all()
        self.addCleanup(self.window.destroy)
        self.view.load_uri(self.server.url + (f"#{page_id}" if page_id else ""))
        self.until("typeof pages !== 'undefined' && pages !== null")

    def js(self, code):
        box = {}

        def done(view, result):
            try:
                box["value"] = view.evaluate_javascript_finish(result).to_json(0)
            except GLib.Error as error:
                box["error"] = error.message
            self.loop.quit()

        self.view.evaluate_javascript(code, -1, None, None, None, done)
        self.loop.run()
        if "error" in box:
            raise AssertionError(box["error"])
        return json.loads(box["value"]) if box["value"] else None

    def pause(self, ms):
        GLib.timeout_add(ms, self.loop.quit)
        self.loop.run()

    def until(self, code, seconds=6):
        limit = time.monotonic() + seconds
        while time.monotonic() < limit:
            try:
                if self.js(f"Boolean({code})"):
                    return
            except AssertionError:
                pass  # o documento ainda está carregando
            self.pause(40)
        self.fail(f"não aconteceu: {code}")

    def click(self, selector):
        self.js(f"document.querySelector({json.dumps(selector)}).click(); 1")

    def text(self, selector):
        return self.js(f"document.querySelector({json.dumps(selector)}).textContent")

    def showing(self, page_id, number):
        path = json.dumps(f"/a/{page_id}/{number}/")
        self.until(
            "document.querySelectorAll('#stage iframe').length === 1 && "
            "!document.querySelector('#stage .loading') && "
            f"document.querySelector('#stage iframe').src.endsWith({path})"
        )

    def test_empty_then_first_page_appears_alone(self):
        self.open()
        self.until("!document.getElementById('empty').hidden")
        page = self.publish("Primeira")
        self.showing(page, 1)
        self.assertTrue(self.js("document.getElementById('empty').hidden"))

    def test_update_reloads_and_offers_the_previous_version(self):
        page = self.publish("Painel")
        self.open(page)
        self.showing(page, 1)
        self.publish("Painel", page_id=page, base=1, note="cores novas")
        self.showing(page, 2)
        self.assertEqual(self.text("#toast-text"), "Atualizada para a v2")
        self.click("#toast-act")
        self.showing(page, 1)
        self.assertEqual(self.text("#version-text"), "v1 de 2")
        self.click("#latest")
        self.showing(page, 2)
        self.assertTrue(self.js("document.getElementById('past').hidden"))

    def test_update_does_not_pull_someone_off_an_old_version(self):
        page = self.publish("Painel")
        self.publish("Painel", page_id=page, base=1)
        self.open(page)
        self.js("pin(1); 1")
        self.showing(page, 1)
        self.publish("Painel", page_id=page, base=2)
        self.until("document.getElementById('toast-text').textContent === 'Saiu a v3 desta página'")
        self.showing(page, 1)

    def test_version_menu_and_restore(self):
        page = self.publish("Painel")
        self.publish("Painel", page_id=page, base=1, note="cores novas")
        self.open(page)
        self.click("#version")
        rows = self.js(
            "[...document.querySelectorAll('#menu .row')].map(r => "
            "r.querySelector('b').textContent + ' ' + r.querySelector('span').textContent)"
        )
        self.assertEqual(rows, ["v2 cores novas", "v1 Primeira versão"])
        self.click("#menu .row:last-child")
        self.showing(page, 1)
        self.click("#restore")
        self.showing(page, 3)
        self.assertEqual(self.store.get(page)["live"], 3)

    def test_background_page_is_marked_as_new_without_stealing_the_screen(self):
        first = self.publish("Primeira")
        self.open(first)
        second = self.publish("Segunda")
        self.until("document.querySelector('#list a.new')")
        self.assertEqual(self.text("#list a.new span"), "Segunda")
        self.showing(first, 1)
        self.click("#list a.new")
        self.showing(second, 1)
        self.assertIsNone(self.js("document.querySelector('#list a.new') && 1"))

    def test_delete_from_the_list_and_undo(self):
        kept, gone = self.publish("Fica"), self.publish("Sai")
        self.open(kept)
        self.showing(kept, 1)
        row = f"#list li:has(a[href='#{gone}'])"
        self.click(row + " button")
        self.click("#menu .danger")
        self.until("document.querySelectorAll('#list a').length === 1")
        self.showing(kept, 1)
        self.click("#toast-act")
        self.until("document.querySelectorAll('#list a').length === 2")
        self.assertEqual(len(self.store.list()), 2)

    def test_deleting_the_open_page_goes_to_its_neighbour_and_undo_returns(self):
        pages = [self.publish("A"), self.publish("B"), self.publish("C")]
        for days, page_id in enumerate(reversed(pages)):
            self.age(page_id, days)
        self.open(pages[1])
        self.click("#more")
        self.click("#menu .danger")
        self.showing(pages[0], 1)
        self.click("#toast-act")
        self.showing(pages[1], 1)

    def age(self, page_id, days):
        page = self.store.get(page_id)
        page["updated"] = (datetime.now(UTC) - timedelta(days=days)).isoformat(timespec="seconds")
        self.store._write_meta(self.store.root / page_id, page)

    def test_list_is_grouped_by_day(self):
        for title, days in (("Hoje", 0), ("Ontem", 1), ("Semana", 4), ("Velha", 60)):
            self.age(self.publish(title), days)
        self.open()
        self.until("document.querySelectorAll('#list h2').length === 4")
        self.assertEqual(
            self.js("[...document.querySelectorAll('#list h2')].map(h => h.textContent)"),
            ["Hoje", "Ontem", "Últimos 7 dias", "Mais antigas"],
        )

    def test_search_shortcut_ignores_accents_and_restores_the_hidden_list(self):
        target = self.publish("Relatório de Março")
        self.open(self.publish("Outra"))
        self.js("setSide(false); 1")
        self.assertTrue(self.js("document.body.classList.contains('closed')"))
        self.js("shortcut('buscar'); 1")
        self.assertEqual(self.js("document.activeElement.id"), "search")
        self.js(
            "const s = document.getElementById('search'); s.value = 'marco'; "
            "s.dispatchEvent(new Event('input')); "
            "s.dispatchEvent(new KeyboardEvent('keydown', {key: 'Enter', bubbles: true})); 1"
        )
        self.showing(target, 1)
        self.assertTrue(self.js("document.body.classList.contains('closed')"))
        self.assertEqual(self.js("document.getElementById('search').value"), "")

    # A página de teste obedece a mensagens próprias, porque a janela não alcança o conteúdo dela.
    TOOLS = """<style>body{margin:0;height:4000px}</style><button id=alvo>Comprar agora</button>
      <input id=nome><input type=checkbox id=aceito><p id=eco></p><script>
      nome.addEventListener('input', () => eco.textContent = nome.value);
      let cliques = 0; alvo.onclick = () => cliques++;
      addEventListener('message', ({data}) => {
        if (data.teste === 'mexe') { scrollTo(0, 900); nome.value = 'Ana'; aceito.checked = true;
          for (const f of [nome, aceito]) f.dispatchEvent(new Event('input', {bubbles: true})); }
        if (data.teste === 'rola') scrollTo(0, data.y);
        if (data.teste === 'clica') alvo.click();
        if (data.teste === 'forja') parent.postMessage({slate: {tipo: 'escolhido', seletor: 'x', trecho: 'y', html: 'z'}}, '*');
        if (data.teste) parent.postMessage({retrato: [Math.round(scrollY), nome.value, aceito.checked, eco.textContent, cliques]}, '*');
      });</script>"""

    def listen(self):
        self.js(
            "window.retrato = null; addEventListener('message', e => { "
            "if (e.data.retrato) window.retrato = e.data.retrato; }); 1"
        )

    def page_does(self, action, slot="slot", **extra):
        message = json.dumps({"teste": action, **extra})
        self.js(f"window.retrato = null; shown('{slot}').contentWindow.postMessage({message}, '*'); 1")
        self.until("window.retrato")
        return self.js("window.retrato")

    def test_update_keeps_scroll_and_what_was_typed(self):
        page = self.publish("Painel", self.TOOLS)
        self.open(page)
        self.showing(page, 1)
        self.listen()
        self.assertEqual(self.page_does("mexe")[1:3], ["Ana", True])
        self.publish("Painel", self.TOOLS, page_id=page, base=1)
        self.showing(page, 2)
        self.assertEqual(self.page_does("ler"), [900, "Ana", True, "Ana", 0])

    def test_new_page_elsewhere_warns_and_opens_only_on_request(self):
        first = self.publish("Primeira")
        self.open(first)
        self.showing(first, 1)
        second = self.publish("Segunda")
        self.until("document.getElementById('toast-text').textContent === 'Página nova: Segunda'")
        self.showing(first, 1)
        self.click("#toast-act")
        self.showing(second, 1)

    def test_version_warning_leaves_with_its_page(self):
        first, second = self.publish("Primeira"), self.publish("Segunda")
        self.open(first)
        self.showing(first, 1)
        self.publish("Primeira", page_id=first, base=1)
        self.showing(first, 2)
        self.assertFalse(self.js("document.getElementById('toast').hidden"))
        self.js(f"location.hash = '{second}'; 1")
        self.showing(second, 1)
        self.assertTrue(self.js("document.getElementById('toast').hidden"))

    def test_opening_a_page_published_a_moment_ago_goes_to_it(self):
        first = self.publish("Primeira")
        self.open(first)
        self.showing(first, 1)
        self.js("window.EventSource = null; refresh = refresh; 1")
        second = self.publish("Segunda")
        self.publish("Primeira", page_id=first, base=1)
        self.js(f"location.hash = '{second}'; 1")
        self.showing(second, 1)

    def test_escape_works_after_clicking_back_on_the_page(self):
        page = self.publish(
            "Loja",
            self.TOOLS
            + """<script>addEventListener('message', ({data}) => {
          if (data.esc) dispatchEvent(new KeyboardEvent('keydown', {key: 'Escape'})); })</script>""",
        )
        self.open(page)
        self.showing(page, 1)
        self.listen()
        self.pick()
        self.js("shown('slot').contentWindow.postMessage({esc: 1}, '*'); 1")
        self.until("document.getElementById('composer').hidden && !target")

    def test_disabled_button_can_be_picked(self):
        page = self.publish(
            "Mouse",
            """<button id=alvo disabled>Desfazer</button><script>
          addEventListener('message', ({data}) => { if (data.ponteiro) for (const tipo of ['pointerdown', 'pointerup'])
            alvo.dispatchEvent(new PointerEvent(tipo, {bubbles: true, cancelable: true, clientX: 20, clientY: 20})); });</script>""",
        )
        self.open(page)
        self.showing(page, 1)
        self.click("#ask")
        self.pause(60)
        self.js("shown('slot').contentWindow.postMessage({ponteiro: 1}, '*'); 1")
        self.until("!document.getElementById('composer').hidden")
        self.assertEqual(self.text("#composer label"), "“Desfazer”")

    def test_icon_inside_a_button_means_the_button(self):
        page = self.publish(
            "Mouse",
            self.AREA.replace(
                "900</button>",
                '900</button><button aria-label="Desfazer"><svg width=20 height=20><path d="M0 0h9v9"/></svg></button>',
            ),
        )
        self.open(page)
        self.showing(page, 1)
        self.choose("path", 90, 120)
        self.assertEqual((self.text("#wish-kind"), self.text("#composer label")), ("Botão", "“Desfazer”"))

    def test_page_change_keeps_the_old_one_until_the_new_one_arrives(self):
        first, second = self.publish("Primeira"), self.publish("Segunda")
        self.open(first)
        self.showing(first, 1)
        self.js(
            "window.vazio = 0; window.juntas = 0; (function olha() { const n = document.querySelectorAll('#slot iframe:not(.loading)').length;"
            "if (!n) vazio++; if (n > 1) juntas++; requestAnimationFrame(olha); })(); 1"
        )
        self.js(f"location.hash = '{second}'; 1")
        self.showing(second, 1)
        empty, together = self.js("[window.vazio, window.juntas]")
        self.assertEqual(empty, 0)
        self.assertGreater(together, 2)

    def test_hovering_a_request_does_not_swallow_ctrl_click(self):
        page = self.publish(
            "Mouse",
            self.AREA
            + "<script>let livres = 0; alvo.onclick = () => parent.postMessage({retrato: ++livres}, '*')</script>",
        )
        self.store.ask(page, 1, [{"pedido": "x", "seletor": "#alvo"}])
        self.open(page)
        self.showing(page, 1)
        self.listen()
        self.click("#requests")
        self.js("document.querySelector('#menu li').dispatchEvent(new PointerEvent('pointerenter')); 1")
        self.pause(100)
        self.click_in_page("#alvo", ctrl=True)
        self.until("window.retrato === 1")

    def offer(self):
        page = self.publish("Capa", "<h1>Atual</h1>")
        sources = []
        for letter in "ab":
            sources.append(self.tmp / f"{letter}.html")
            sources[-1].write_text(f"<!doctype html><title>x</title><h1>{letter}</h1>", "utf-8")
        self.store.offer(sources, ["Clara", "Escura"], page_id=page, base=1)
        return page

    def test_options_are_shown_and_the_chosen_one_becomes_the_page(self):
        page = self.offer()
        self.open(page)
        self.until("document.querySelectorAll('.option iframe').length === 2")
        self.assertEqual(
            self.js(
                "[...document.querySelectorAll('.option header')].map(h => h.children[0].textContent + ' ' + h.children[1].textContent)"
            ),
            ["A Clara", "B Escura"],
        )
        self.click("#choices")
        self.assertTrue(self.js("document.getElementById('options').hidden"))
        self.assertEqual(self.text("#choices"), "2 opções")
        self.click("#choices")
        self.click(".option:nth-child(2) .main")
        self.showing(page, 2)
        self.assertTrue(
            self.js("document.getElementById('options').hidden && document.getElementById('requests').hidden")
        )
        self.assertIn("<h1>b</h1>", (self.store.version_dir(page) / "index.html").read_text("utf-8"))

    def test_none_of_the_options_becomes_a_request_with_context(self):
        page = self.offer()
        self.open(page)
        self.until("!document.getElementById('options').hidden")
        self.click("#ask")
        self.write_wish("mistura as duas")
        self.click("#composer .main")
        self.until("document.getElementById('requests').textContent === '1 pedido aberto'")
        self.assertEqual(self.store.requests(page)[0]["contexto"], "Vendo as opções A (Clara), B (Escura)")

    TYPES = """<script>addEventListener('message', ({data}) => { const alvo = document.querySelector('[contenteditable]');
      if (!data.digita || !alvo) return; alvo.textContent = data.digita;
      alvo.dispatchEvent(new KeyboardEvent('keydown', {key: 'Enter', bubbles: true, cancelable: true})); });</script>"""

    def type_text(self, text):
        self.click("#wish-text")
        self.pause(120)
        self.js(f"shown('slot').contentWindow.postMessage({json.dumps({'digita': text})}, '*'); 1")

    def test_text_is_edited_in_place_without_the_session(self):
        page = self.publish("Mouse", self.AREA + self.TYPES)
        self.open(page)
        self.showing(page, 1)
        self.choose("h2", 90, 60)
        self.type_text("Velocidade")
        self.showing(page, 2)
        self.assertIn("<h2>Velocidade</h2>", (self.store.version_dir(page) / "index.html").read_text("utf-8"))
        self.assertEqual(self.store.requests(page), [])

    def test_text_built_by_code_turns_into_a_request(self):
        page = self.publish(
            "Mouse",
            "<h2 id=t></h2><script>t.textContent = 'Olá, ' + 'mundo'</script>"
            + self.AREA.replace("<h2>Sensibilidade</h2>", "")
            + self.TYPES,
        )
        self.open(page)
        self.showing(page, 1)
        self.choose("#t", 90, 20)
        self.type_text("Oi")
        self.until("document.getElementById('requests').textContent === '1 pedido aberto'")
        self.assertEqual(self.store.requests(page)[0]["pedido"], "Trocar o texto “Olá, mundo” por “Oi”")
        self.assertEqual(self.store.get(page)["live"], 1)

    def test_page_with_memory_remembers_across_versions(self):
        body = (
            self.TOOLS
            + "<script>document.documentElement.dataset.memoria = ''; addEventListener('slate', ({detail}) => "
            "{ detail.guardar('vezes', (detail.ler('vezes') || 0) + 1); });</script>"
        )
        page = self.publish("Lista", body)
        self.open(page)
        self.showing(page, 1)
        self.listen()
        self.page_does("mexe")
        limit = time.monotonic() + 5
        while time.monotonic() < limit and len(self.store.memory(page).get("campos", [])) < 2:
            self.pause(50)
        self.assertEqual(self.store.memory(page)["valores"], {"vezes": 1})
        self.publish("Outra")
        self.until("pages.length === 2")
        self.js("location.hash = pages.find(p => p.id !== currentId()).id; 1")
        self.until("document.title === 'Outra' && !document.querySelector('#stage .loading, #stage .leaving')")
        self.js(f"location.hash = '{page}'; 1")
        self.showing(page, 1)
        self.assertEqual(self.page_does("ler")[1:3], ["Ana", True])

    def test_closing_the_box_does_not_lose_the_text(self):
        page = self.publish("Mouse", self.AREA)
        self.open(page)
        self.showing(page, 1)
        self.choose("#alvo", 90, 120)
        self.write_wish("texto comprido")
        self.click("#wish-cancel")
        self.assertTrue(self.js("document.getElementById('composer').hidden"))
        self.click("#toast-act")
        self.assertEqual(
            self.js("[document.getElementById('composer').hidden, document.getElementById('wish').value]"),
            [False, "texto comprido"],
        )
        self.click("#composer .main")
        self.until("document.getElementById('requests').textContent === '1 pedido aberto'")
        self.assertEqual(self.store.requests(page)[0]["seletor"], "#alvo")

    def test_unsent_requests_survive_the_window(self):
        page = self.publish("Mouse", self.AREA)
        self.open(page)
        self.showing(page, 1)
        self.choose("#alvo", 90, 120)
        self.write_wish("guardar este")
        self.click("#wish-more")
        self.until("document.getElementById('requests').textContent === '1 para enviar'")
        limit = time.monotonic() + 4
        while time.monotonic() < limit and not self.store.drafts(page):
            self.pause(40)
        self.window.destroy()
        self.open(page)
        self.until("document.getElementById('requests').textContent === '1 para enviar'")

    def test_discarded_request_can_come_back(self):
        page = self.publish("Loja")
        self.store.ask(page, 1, [{"pedido": "um"}])
        self.open(page)
        self.showing(page, 1)
        self.click("#requests")
        self.click("#menu li button")
        self.until("document.getElementById('requests').hidden")
        self.click("#toast-act")
        self.until("document.getElementById('requests').textContent === '1 pedido aberto'")
        self.assertEqual(self.store.requests(page)[0]["estado"], "novo")

    def test_trash_is_reachable_after_the_warning_is_gone(self):
        kept, gone = self.publish("Fica"), self.publish("Apagada ontem")
        self.store.delete(gone)
        self.open(kept)
        self.showing(kept, 1)
        self.click("#trash")
        self.until("document.querySelector('#menu li')")
        self.assertIn("Apagada ontem", self.text("#menu li"))
        self.click("#menu li button")
        self.showing(gone, 1)

    def test_help_opens_without_any_page(self):
        self.open()
        self.js("shortcut('ajuda'); 1")
        self.assertTrue(self.js("document.getElementById('help').open"))

    def test_says_when_the_program_was_updated(self):
        self.open(self.publish("Loja"))
        self.server.code = ["antigo"]
        self.until("document.getElementById('toast-text').textContent === 'O Slate foi atualizado'")

    def test_says_whether_someone_is_waiting_before_sending(self):
        page = self.publish("Mouse", self.AREA)
        self.open(page)
        self.showing(page, 1)
        self.choose("#alvo", 90, 120)
        self.assertIn("Nenhuma sessão esperando", self.text("#wish-status"))
        with self.store.listen(page):
            self.until("document.getElementById('wish-status').textContent === 'O Claude está esperando'")

    def rows_drawn(self):
        """Linhas da lista que o WebKit está mesmo desenhando, e não só guardando no documento."""
        return self.js(
            "[...document.querySelectorAll('#list a span')].filter(s => "
            "s.checkVisibility({contentVisibilityAuto: true, visibilityProperty: true})).length"
        )

    def test_list_rows_never_vanish(self):
        pages = [self.publish(f"Página {number}") for number in range(6)]
        self.open(pages[0])
        if self.js("document.body.classList.contains('closed')"):
            self.click("#toggle")
        missing = []
        for number in range(12):
            self.publish("Página 1", page_id=pages[1], base=number + 1)
            self.pause(260)
            if number % 3 == 0:
                self.js("setSide(false); setSide(true); 1")
            if self.rows_drawn() != 6:
                missing.append((number, self.rows_drawn()))
        self.assertEqual(missing, [])

    def test_choosing_a_search_result_brings_the_whole_list_back(self):
        self.publish("Primeira")
        self.publish("Segunda")
        self.open(self.publish("Terceira"))
        self.js(
            "const s = document.getElementById('search'); s.value = 'segunda'; s.dispatchEvent(new Event('input')); 1"
        )
        self.click("#list a")
        self.assertEqual(self.js("document.querySelectorAll('#list a').length"), 3)

    def test_project_is_listed_and_searchable(self):
        path = self.tmp / "p.html"
        path.write_text("<title>Telas</title>", "utf-8")
        self.store.publish(path, project="MouseHub")
        self.open(self.publish("Outra"))
        self.assertIn(
            "MouseHub · ", self.js("[...document.querySelectorAll('#list small')].map(s => s.textContent).join()")
        )
        self.js(
            "const s = document.getElementById('search'); s.value = 'mousehub'; s.dispatchEvent(new Event('input')); 1"
        )
        self.assertEqual(self.js("[...document.querySelectorAll('#list a span')].map(s => s.textContent)"), ["Telas"])

    def test_compare_shows_both_versions_and_scrolls_together(self):
        page = self.publish("Painel", self.TOOLS)
        self.publish("Painel", self.TOOLS, page_id=page, base=1)
        self.open(page)
        self.showing(page, 2)
        self.listen()
        self.click("#version")
        self.click("#compare")
        self.until("shown('old-slot') && shown('old-slot').src.endsWith('/1/') && shown('slot').src.endsWith('/2/')")
        self.assertEqual(self.text("#version-text"), "v1 e v2")
        self.pause(200)
        self.page_does("rola", y=1200)
        self.pause(200)
        self.assertAlmostEqual(self.page_does("ler", "old-slot")[0], 1200, delta=5)
        self.click("#latest")
        self.showing(page, 2)

    def pick(self):
        self.click("#ask")
        self.pause(60)
        clicks = self.page_does("clica")[4]
        self.until("!document.getElementById('composer').hidden")
        return clicks

    def write_wish(self, text):
        self.js(f"document.getElementById('wish').value = {json.dumps(text)}; 1")

    def test_point_write_and_send(self):
        page = self.publish("Loja", self.TOOLS)
        self.open(page)
        self.showing(page, 1)
        self.listen()
        self.assertEqual(self.pick(), 0, "apontar não pode acionar o botão da página")
        self.assertEqual(self.text("#composer label"), "“Comprar agora”")
        self.write_wish("  deixa menor ")
        self.click("#wish-more")
        self.assertEqual(self.text("#requests"), "1 para enviar")
        self.click("#hint-all")
        self.write_wish("mais contraste")
        self.click("#composer .main")
        self.until("document.getElementById('requests').textContent === '2 pedidos abertos'")
        first, second = self.store.requests(page)
        self.assertEqual(
            (first["pedido"], first["seletor"], first["versao"], first["estado"]), ("deixa menor", "#alvo", 1, "novo")
        )
        self.assertIn("<button", first["html"])
        self.assertEqual((second["pedido"], second["seletor"]), ("mais contraste", ""))
        self.assertIn("Nenhuma sessão", self.text("#toast-text"))

    def test_page_cannot_open_the_request_box_by_itself(self):
        page = self.publish("Loja", self.TOOLS)
        self.open(page)
        self.showing(page, 1)
        self.listen()
        self.page_does("forja")
        self.pause(100)
        self.assertTrue(self.js("document.getElementById('composer').hidden"))
        self.assertEqual(self.store.requests(page), [])

    AREA = (
        """<style>body{margin:0}main{height:1500px;padding:40px}</style><main id=area><section style="width:300px;padding:30px">
      <h2>Sensibilidade</h2><button id=alvo>900</button><p>Lento</p></section>"""
        + "<p>Rápido</p>" * 40
        + """</main><script>
      addEventListener('message', ({data}) => { if (data.onde) document.querySelector(data.onde).dispatchEvent(
        new MouseEvent('click', {bubbles: true, cancelable: true, ctrlKey: data.ctrl, clientX: data.x, clientY: data.y})); });</script>"""
    )

    def click_in_page(self, selector, x=90, y=120, ctrl=False):
        message = json.dumps({"onde": selector, "x": x, "y": y, "ctrl": ctrl})
        self.js(f"shown('slot').contentWindow.postMessage({message}, '*'); 1")

    def choose(self, selector, x, y):
        self.click("#ask")
        self.pause(60)
        self.click_in_page(selector, x, y)
        self.until("!document.getElementById('composer').hidden")

    def test_box_opens_beside_the_click_on_a_large_area(self):
        page = self.publish("Mouse", self.AREA)
        self.open(page)
        self.showing(page, 1)
        self.choose("#area", 200, 300)
        x, y = self.js(
            "(() => { const c = document.getElementById('composer').getBoundingClientRect(), "
            "s = document.getElementById('stage').getBoundingClientRect(); return [c.left - s.left, c.top - s.top]; })()"
        )
        self.assertAlmostEqual(x, 210, delta=2)
        self.assertAlmostEqual(y, 310, delta=2)
        self.assertEqual((self.text("#wish-kind"), self.text("#composer label")), ("Área", "“Sensibilidade”"))

    def test_selection_grows_and_shrinks_without_losing_the_text(self):
        page = self.publish("Mouse", self.AREA)
        self.open(page)
        self.showing(page, 1)
        self.choose("#alvo", 90, 120)
        self.assertEqual((self.text("#wish-kind"), self.text("#composer label")), ("Botão", "“900”"))
        self.assertTrue(self.js("document.getElementById('wish-less').disabled"))
        self.write_wish("mais espaço")
        self.click("#wish-wide")
        self.until("document.getElementById('wish-kind').textContent === 'Área'")
        self.click("#wish-less")
        self.until("document.getElementById('wish-kind').textContent === 'Botão'")
        self.click("#wish-wide")
        self.until("document.getElementById('wish-kind').textContent === 'Área'")
        self.click("#composer .main")
        self.until("document.getElementById('requests').textContent === '1 pedido aberto'")
        sent = self.store.requests(page)[0]
        self.assertEqual((sent["pedido"], sent["seletor"]), ("mais espaço", "#area > section"))

    def test_request_carries_what_the_person_was_seeing(self):
        page = self.publish(
            "Mouse",
            '<nav><a href="#" aria-current="page">DPI</a></nav>'
            + self.AREA.replace("900</button>", '900<svg><path d="M0 0h9"/></svg></button>'),
        )
        self.open(page)
        self.showing(page, 1)
        self.choose("#alvo", 90, 120)
        self.write_wish("maior")
        self.click("#composer .main")
        self.until("document.getElementById('requests').textContent === '1 pedido aberto'")
        sent = self.store.requests(page)[0]
        self.assertIn("aba aberta: DPI", sent["contexto"])
        self.assertIn("abaixo do título “Sensibilidade”", sent["contexto"])
        self.assertEqual(sent["especie"], "Botão")
        self.assertRegex(sent["medida"], r"^\d+×\d+ em x \d+, y \d+$")
        self.assertIn("font: ", sent["estilo"])
        self.assertIn("<svg></svg>", sent["html"])

    def test_ctrl_picks_several_elements_for_one_request(self):
        page = self.publish("Mouse", self.AREA)
        self.open(page)
        self.showing(page, 1)
        self.click("#ask")
        self.pause(60)
        self.click_in_page("#alvo", ctrl=True)
        self.click_in_page("h2", ctrl=True)
        self.click_in_page("section p", ctrl=True)
        self.until("document.getElementById('hint').textContent.startsWith('3 escolhidos')")
        self.assertTrue(self.js("document.getElementById('composer').hidden"), "com o Ctrl preso ainda se escolhe")
        self.click_in_page("h2", ctrl=True)
        self.until("document.getElementById('hint').textContent.startsWith('2 escolhidos')")
        self.js("dispatchEvent(new KeyboardEvent('keyup', {key: 'Control'})); 1")
        self.until("!document.getElementById('composer').hidden")
        self.assertEqual((self.text("#wish-kind"), self.text("#composer label")), ("2 elementos", "900, Lento"))
        self.write_wish("mesma altura")
        self.click_in_page("h2", ctrl=True)
        self.until("document.getElementById('wish-kind').textContent === '3 elementos'")
        self.click("#composer .main")
        self.until("document.getElementById('requests').textContent === '1 pedido aberto'")
        sent = self.store.requests(page)[0]
        self.assertEqual(
            [sent["pedido"], sent["seletor"], *(item["seletor"] for item in sent["mais"])],
            ["mesma altura", "#alvo", "#area > section > p", "#area > section > h2"],
        )

    def test_version_ticks_go_to_that_version(self):
        page = self.publish("Painel")
        for base in (1, 2):
            self.publish("Painel", page_id=page, base=base)
        self.open(page)
        self.showing(page, 3)
        self.click("#ticks button:nth-child(2)")
        self.showing(page, 2)
        self.assertEqual(self.text("#version-text"), "v2 de 3")

    def test_long_list_is_cut_but_searchable(self):
        for number in range(85):
            self.publish(f"Página {number}")
        self.open()
        self.until("document.querySelectorAll('#list a').length === 80")
        self.assertEqual(self.text("#list-more"), "Mostrar mais 5")
        self.click("#list-more")
        self.assertEqual(self.js("document.querySelectorAll('#list a').length"), 85)

    def test_solved_request_is_reported_and_open_one_can_be_dismissed(self):
        page = self.publish("Loja")
        self.store.ask(page, 1, [{"pedido": "um"}, {"pedido": "dois"}])
        self.open(page)
        self.showing(page, 1)
        self.store.publish(self.tmp / "p.html", page_id=page, base=1, done=[1])
        self.showing(page, 2)
        self.assertEqual(self.text("#toast-text"), "Atualizada para a v2, 1 pedido feito")
        self.click("#requests")
        self.assertIn("Feito na v2", self.text("#menu"))
        self.click("#menu li button")
        self.until("document.getElementById('requests').textContent === 'Pedidos'")
        self.assertEqual([item["pedido"] for item in self.store.requests(page)], ["um"])

    def test_escape_leaves_pointing(self):
        page = self.publish("Loja", self.TOOLS)
        self.open(page)
        self.showing(page, 1)
        self.click("#ask")
        self.js("dispatchEvent(new KeyboardEvent('keydown', {key: 'Escape'})); 1")
        self.assertEqual(self.js("[picking, document.getElementById('hint').hidden]"), [False, True])

    def test_title_is_text_never_markup(self):
        self.open(self.publish("&lt;img src=x onerror=alert(1)&gt;"))
        self.until("document.querySelector('#list a')")
        self.assertEqual(self.text("#title"), "<img src=x onerror=alert(1)>")
        self.assertIsNone(self.js("document.querySelector('#bar img, #list img') && 1"))


class NarrowViewerTest(ViewerTest):
    """A mesma interface numa janela estreita, em que a lista abre por cima da página."""

    width = 600

    def test_list_starts_closed_and_closes_after_choosing(self):
        first, second = self.publish("Primeira"), self.publish("Segunda")
        self.open(first)
        self.assertTrue(self.js("document.body.classList.contains('closed')"))
        self.click("#toggle")
        self.click(f"#list a[href='#{second}']")
        self.showing(second, 1)
        self.assertTrue(self.js("document.body.classList.contains('closed')"))


if __name__ == "__main__":
    unittest.main()
