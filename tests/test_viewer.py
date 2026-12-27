"""A interface de verdade: viewer.html no WebKit, fora da tela. Precisa de sessão gráfica (ou xvfb-run)."""

import gc
import json
import os
import subprocess
import sys
import tempfile
import time
import unittest
from datetime import UTC, datetime, timedelta
from pathlib import Path
from unittest import mock

os.environ.setdefault("WEBKIT_DISABLE_COMPOSITING_MODE", "1")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import gi

gi.require_version("Gtk", "3.0")
gi.require_version("WebKit2", "4.1")
import slate
from gi.repository import GLib, Gtk, WebKit2
from slate import Actions, Covers, Handler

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
        self.browse(self.server.url + (f"#{page_id}" if page_id else ""))
        self.until("typeof pages !== 'undefined' && pages !== null")

    def browse(self, address):
        self.window = Gtk.OffscreenWindow()
        self.window.set_default_size(self.width, 820)
        self.view = WebKit2.WebView(web_context=WebKit2.WebContext.new_ephemeral())
        self.view.get_settings().set_hardware_acceleration_policy(WebKit2.HardwareAccelerationPolicy.NEVER)
        self.window.add(self.view)
        self.window.show_all()
        self.addCleanup(self.window.destroy)
        self.view.load_uri(address)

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
            "document.querySelectorAll('#stage iframe:not(.kept)').length === 1 && "
            "!document.querySelector('#stage .loading') && "
            f"document.querySelector('#stage iframe:not(.kept)').src.endsWith({path})"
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
            "window.vazio = 0; window.juntas = 0; (function olha() { const n = document.querySelectorAll('#slot iframe:not(.loading, .kept)').length;"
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

    # duas telas em que o mesmo endereço cai em desenhos diferentes, e uma pergunta: quantos contornos há na página?
    TWINS = """<nav><button id=um aria-current=page>Rotação</button><button id=dois>Sincronia</button></nav><h2>Rotação</h2>
      <svg width=200 height=80></svg><script>
      dois.onclick = () => { um.ariaCurrent = 'false'; dois.ariaCurrent = 'page'; document.querySelector('h2').textContent = 'Sincronia'; };
      addEventListener('message', ({data}) => { if (data.aperta) document.querySelector(data.aperta).click();
        if (data.conta) parent.postMessage({retrato: 'há ' + document.documentElement.querySelectorAll(':scope > div').length}, '*'); });</script>"""

    def outlines(self):
        self.pause(80)
        self.js("window.retrato = null; shown('slot').contentWindow.postMessage({conta: 1}, '*'); 1")
        self.until("window.retrato !== null")
        return int(self.js("window.retrato").removeprefix("há "))

    def hover_request(self, place=1, name="pointerenter"):
        self.js(f"document.querySelector('#menu li:nth-child({place})').dispatchEvent(new PointerEvent('{name}')); 1")

    def test_request_is_outlined_only_where_it_was_made(self):
        page = self.publish("Mouse", self.TWINS)
        where = {"seletor": "body > svg", "html": "<svg>"}
        here = {"pedido": "x", "contexto": "aba aberta: Rotação; abaixo do título “Rotação”; tela 9×9", **where}
        self.store.ask(page, 1, [here, {**here, "pedido": "feito"}])
        self.store.finish(page, [2])
        self.open(page)
        self.showing(page, 1)
        self.listen()
        self.click("#requests")
        self.hover_request()
        self.assertEqual(self.outlines(), 1)
        self.hover_request(name="pointerleave")
        self.assertEqual(self.outlines(), 0)
        self.js("document.querySelector('#menu .done li').dispatchEvent(new PointerEvent('pointerenter')); 1")
        self.assertEqual(self.outlines(), 0, "um pedido feito fala de uma versão que já passou")
        self.js("shown('slot').contentWindow.postMessage({aperta: '#dois'}, '*'); 1")
        self.hover_request()
        self.assertEqual(self.outlines(), 0, "noutra tela, o mesmo endereço é outra coisa")

    def test_outline_leaves_with_the_list_of_requests(self):
        page = self.publish("Mouse", self.TWINS)
        self.store.ask(page, 1, [{"pedido": "x", "seletor": "body > svg"}, {"pedido": "y"}])
        self.open(page)
        self.showing(page, 1)
        self.listen()
        self.click("#requests")
        self.hover_request()
        self.assertEqual(self.outlines(), 1)
        self.js("closeMenu(); 1")
        self.assertEqual(self.outlines(), 0)
        self.click("#requests")
        self.hover_request()
        self.store.finish(page, [1])  # a lista se refaz com o mouse em cima, e a linha some sem avisar
        self.until("document.getElementById('menu').textContent.includes('1 feito')")
        self.assertEqual(self.outlines(), 0)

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
                "[...document.querySelectorAll('.thumb .name')].map(h => h.children[0].textContent + ' ' + h.children[1].textContent)"
            ),
            ["A Clara", "B Escura"],
        )
        self.click("#choices")
        self.assertTrue(self.js("document.getElementById('options').hidden"))
        self.assertEqual(self.text("#choices"), "2 opções")
        self.click("#choices")
        self.click(".thumb:nth-child(2)")
        self.click("#options .main")
        self.showing(page, 2)
        self.assertTrue(
            self.js("document.getElementById('options').hidden && document.getElementById('requests').hidden")
        )
        self.assertIn("<h1>b</h1>", (self.store.version_dir(page) / "index.html").read_text("utf-8"))

    def test_none_of_the_options_becomes_a_request_with_context(self):
        page = self.offer()
        self.open(page)
        self.until("!document.getElementById('options').hidden")
        self.click("#options .none")
        self.write_wish("mistura as duas")
        self.click("#composer .main")
        self.until("document.getElementById('requests').textContent === '1 pedido aberto'")
        self.assertEqual(self.store.requests(page)[0]["contexto"], "Vendo as opções A (Clara), B (Escura)")

    KEYS = """<!doctype html><title>x</title><h1>Opção</h1><div style="height:4000px"></div><script>
      addEventListener('message', ({data}) => {
        if (data.aperta) document.body.dispatchEvent(new KeyboardEvent('keydown', {key: data.aperta, bubbles: true, cancelable: true}));
        if (data.titulo) document.querySelector('h1').click(); });
      </script>"""

    def offer_four(self):
        page, sources = self.publish("Opções", "<p>antes"), []
        for letter in "abcd":
            sources.append(self.tmp / f"{letter}.html")
            sources[-1].write_text(self.KEYS, "utf-8")
        self.store.offer(sources, ["Riscos", "Lousas", "Letra", "Mira"], page_id=page, base=1)
        self.open(page)
        self.until("document.querySelectorAll('.option iframe').length === 4")
        return page

    def test_a_long_option_name_does_not_push_the_thumbnails_out_of_the_column(self):
        page = self.publish("Opções", "<p>antes")
        source = self.tmp / "opcao.html"
        source.write_text(self.KEYS, "utf-8")
        names = ["Lista e painel, como Desempenho e Macros", "Dois painéis lado a lado", "Nomesemespaço" * 5]
        self.store.offer([source] * 3, names, page_id=page, base=1)
        self.open(page)
        self.until("document.querySelectorAll('.thumb').length === 3 && !document.querySelector('.offer.coming')")
        self.assertEqual(
            self.js("""(() => {
              const right = document.querySelector('.thumbs').getBoundingClientRect().right;
              return [...document.querySelectorAll('.thumb')].filter(thumb => {
                const name = thumb.querySelector('.name span');
                return thumb.getBoundingClientRect().right > right + 0.5 || name.scrollWidth > name.clientWidth;
              }).map(thumb => thumb.dataset.key);
            })()"""),
            [],
            "miniatura ou nome cortado",
        )

    # a página refaz o body inteiro, como fazem as que se redesenham a cada clique
    REDRAWN = """<!doctype html><html lang=pt><head><title>Refeita</title></head><body><script>
      const wide = family => { const text = document.createElement('span'); text.textContent = 'Segurar e andar';
        text.style.cssText = 'position:absolute;font:600 40px ' + family; document.body.append(text);
        return text.getBoundingClientRect().width; };
      const measure = () => document.fonts.load('600 40px "DM Sans"').then(() => [wide('"DM Sans", monospace'), wide('monospace')]);
      const redraw = async () => { const before = await measure(); document.body.innerHTML = '<p>de novo</p>';
        return [before, await measure()]; };
      onload = () => redraw().then(widths => { window.widths = widths; parent.postMessage({ widths }, '*'); });
      </script></body></html>"""

    def check_widths(self):
        before, after = self.js("window.widths")
        self.assertNotEqual(before[0], before[1], "a fonte nem chegou a valer")
        self.assertEqual(after, before, "a página trocou de fonte ao se refazer")

    def test_a_page_that_redraws_its_body_keeps_the_font(self):
        other = self.publish("Outra")
        source = self.tmp / "refeita.html"
        source.write_text(self.REDRAWN, "utf-8")
        page = self.store.publish(source)[0]["id"]
        self.open(other)
        self.showing(other, 1)
        self.js("addEventListener('message', e => { if (e.data?.widths) window.widths = e.data.widths; }); 1")
        self.js(f"location.hash = '{page}'; 1")
        self.until("window.widths")
        self.check_widths()

    def test_a_saved_html_that_redraws_its_body_keeps_the_font(self):
        source, target = self.tmp / "refeita.html", self.tmp / "salva.html"
        source.write_text(self.REDRAWN, "utf-8")
        page = self.store.publish(source)[0]["id"]
        self.assertEqual(slate.run(self.store.root, "salvar", page, target).returncode, 0)
        self.browse(target.as_uri())
        self.until("window.widths")
        self.check_widths()

    def near(self):
        return self.js("[...document.querySelectorAll('.option:not([inert])')].map(o => o.dataset.key).join('')")

    def press(self, key):
        self.js(f"document.body.dispatchEvent(new KeyboardEvent('keydown', {{key: '{key}', bubbles: true}})); 1")

    def test_options_are_seen_one_at_a_time_and_the_arrows_walk_through_them(self):
        self.offer_four()
        self.assertEqual(self.near(), "a")
        self.click(".thumb:nth-child(2)")
        self.assertEqual((self.near(), self.text(".thumb[aria-pressed=true] .name")), ("b", "BLousas"))
        walked = []
        for key in ("ArrowRight", "ArrowRight", "ArrowRight", "ArrowLeft"):
            self.press(key)
            walked.append(self.near())
        self.assertEqual(walked, ["c", "d", "a", "d"])

    def test_changing_option_neither_blinks_nor_resizes(self):
        """A antiga fica inteira por baixo até a nova terminar de aparecer, e nenhuma página muda de tamanho."""
        self.offer_four()
        sizes = "[...document.querySelectorAll('.option iframe')].map(f => f.style.width + f.style.height).join()"
        before = self.js(sizes)
        self.click(".thumb:nth-child(3)")
        shown = "[...document.querySelectorAll('.option')].map(o => getComputedStyle(o).opacity)"
        old, _, new, _ = self.js(shown)
        self.assertEqual(old, "1")
        self.assertLess(float(new), 1)
        self.until(f"{shown}.join() === '0,0,1,0'")
        self.assertEqual(self.js(sizes), before)

    def test_option_chosen_right_after_a_resize_fills_its_place(self):
        """As escondidas só acompanham a janela depois que ela para, e a escolhida nesse meio-tempo ficava de fora."""
        self.offer_four()
        fills = """[...document.querySelectorAll('.option')].map(box =>
          Math.abs(box.firstChild.getBoundingClientRect().width - box.clientWidth) < 1
          && parseFloat(box.firstChild.style.width) >= 960)"""
        self.assertEqual(self.js(fills), [True] * 4, "ao abrir")
        self.pause(500)
        self.js("document.getElementById('stage').style.marginRight = '120px'; 1")
        self.until(f"{fills}[0] && !{fills}[2]")  # a da frente já acompanhou, e as outras esperam
        self.click(".thumb:nth-child(3)")
        self.assertTrue(self.js(fills)[2], "ao escolher")
        self.until(f"{fills}.every(Boolean)")

    def test_miniatures_show_every_option_whole(self):
        self.server.covers = covers = Covers(self.store)
        page = self.offer_four()
        self.assertEqual(self.js("document.querySelectorAll('.mini.coming').length"), 4)
        token = self.store.get(page)["options"]["token"]
        for letter in "abcd":
            covers.make_option(page, token, letter)
        self.until("[...document.querySelectorAll('.mini img')].filter(i => i.naturalWidth).length === 4")
        self.assertEqual(
            self.js(
                "[...document.querySelectorAll('.mini')].map(m => Math.round(m.firstChild.getBoundingClientRect().width - m.clientWidth))"
            ),
            [0, 0, 0, 0],
        )
        self.assertEqual(self.js("document.querySelectorAll('.mini.coming').length"), 0)

    def test_only_the_options_already_seen_are_loaded(self):
        """Quatro páginas vivas mais quatro miniaturas vivas deixavam a janela pesada."""
        self.offer_four()
        loaded = "[...document.querySelectorAll('#stage iframe[src]')].map(f => f.src.split('/').at(-2)).join('')"
        self.until("document.querySelector('.option.loaded')")
        self.pause(600)
        self.assertEqual(self.js(loaded), "a")
        self.click(".thumb:nth-child(3)")
        self.until("document.querySelector('.option.loaded.near')?.dataset.key === 'c'")
        self.assertEqual(self.js(loaded), "ac")

    # conta os quadros que recebe e as voltas de uma animação sem fim, e diz quando perguntam
    PACE = """<style>@keyframes gira{to{transform:rotate(1turn)}} i{display:block;width:9px;height:9px;animation:gira 1s infinite}</style><i></i>
      <script>let n = 0; (function conta() { n++; requestAnimationFrame(conta); })();
      addEventListener('message', ({data}) => { if (data.conta)
        parent.postMessage({retrato: [n, document.getAnimations()[0].currentTime]}, '*'); });</script>"""

    def paces(self, frame="shown('slot')", ms=1000):
        """Quantos quadros a página e a janela tiveram no mesmo tempo, e quanto a animação dela andou."""
        self.listen()
        self.js("if (!window.meus) { meus = 0; (function conta() { meus++; requestAnimationFrame(conta); })(); } 1")

        def now():
            self.js(f"window.retrato = null; {frame}.contentWindow.postMessage({{conta: 1}}, '*'); 1")
            self.until("window.retrato !== null")
            return self.js("[...window.retrato, window.meus]")

        before = now()
        self.pause(ms)
        return [round(after - was) for was, after in zip(before, now(), strict=True)]

    def test_page_moves_as_smoothly_as_the_window_before_any_click(self):
        """O WebKit segura uma página isolada em 30 quadros por segundo até a pessoa clicar nela."""
        page = self.publish("Animada", self.PACE)
        self.open(page)
        self.showing(page, 1)
        theirs, _, ours = self.paces()
        self.assertGreater(ours, 40, "a própria janela precisa passar de 30 para a comparação valer")
        self.assertGreater(theirs, ours * 0.8)

    def test_cancelled_frame_never_comes(self):
        page = self.publish(
            "Cancela",
            """<script>addEventListener('message', ({data}) => { if (!data.conta) return;
              const veio = [], dois = () => veio.push('dois');
              requestAnimationFrame(() => { veio.push('um'); cancelAnimationFrame(segundo); });
              const segundo = requestAnimationFrame(dois);
              cancelAnimationFrame(requestAnimationFrame(() => veio.push('nunca')));
              setTimeout(() => parent.postMessage({retrato: veio.join()}, '*'), 300); });</script>""",
        )
        self.open(page)
        self.showing(page, 1)
        self.listen()
        self.js("window.retrato = null; shown('slot').contentWindow.postMessage({conta: 1}, '*'); 1")
        self.until("window.retrato !== null")
        self.assertEqual(self.js("window.retrato"), "um")

    # nasce com um número sorteado: se ele voltar igual, a página é a mesma e não foi carregada de novo
    BORN = """<div style="height:4000px"></div><script>const numero = Math.random(); let voltas = 0;
      (function conta() { voltas++; requestAnimationFrame(conta); })();
      addEventListener('message', ({data}) => { if (data.desce) scrollTo(0, data.desce);
        if (data.conta) parent.postMessage({retrato: [numero, scrollY, voltas]}, '*'); });</script>"""

    def born(self, frame="shown('slot')"):
        self.js(f"window.retrato = null; {frame}.contentWindow.postMessage({{conta: 1}}, '*'); 1")
        self.until("window.retrato !== null")
        return self.js("window.retrato")

    def go(self, page_id, number=1):
        self.js(f"location.hash = '{page_id}'; 1")
        self.showing(page_id, number)

    def test_page_seen_a_moment_ago_comes_back_as_it_was_left(self):
        page, other = self.publish("Primeira", self.BORN), self.publish("Segunda", self.BORN)
        self.open(page)
        self.showing(page, 1)
        self.listen()
        self.js("shown('slot').contentWindow.postMessage({desce: 700}, '*'); 1")
        self.pause(100)
        number, top, _ = self.born()
        self.assertEqual(top, 700)
        self.go(other)
        self.assertNotEqual(self.born()[0], number)
        away = "document.querySelector('#slot iframe.kept')"
        before = self.born(away)[2]
        self.pause(400)
        self.assertEqual(self.born(away)[2], before, "guardada, ela não se mexe")
        self.go(page)
        self.assertEqual(self.born()[:2], [number, 700])
        before = self.born()[2]
        self.pause(400)
        self.assertGreater(self.born()[2], before + 5)

    def test_reload_really_reloads_a_page_that_had_been_kept(self):
        page, other = self.publish("Primeira", self.BORN), self.publish("Segunda")
        self.open(page)
        self.showing(page, 1)
        self.listen()
        self.go(other)
        self.go(page)
        number = self.born()[0]
        self.js("shortcut('recarregar'); 1")
        self.pause(100)
        self.showing(page, 1)
        self.assertNotEqual(self.born()[0], number)

    def test_kept_page_leaves_when_it_changes_or_is_deleted(self):
        page, gone, other = (self.publish(name, self.BORN) for name in ("Primeira", "Apagada", "Segunda"))
        self.open(page)
        self.showing(page, 1)
        self.go(gone)
        self.go(other)
        kept = "[...document.querySelectorAll('#slot iframe.kept')].map(f => f.dataset.page).join()"
        self.assertEqual(self.js(kept), f"{page},{gone}")
        self.store.delete(gone)
        self.until("pages.length === 2")
        self.assertEqual(self.js(kept), page)
        self.publish("Primeira", self.BORN, page_id=page, base=1)
        self.until("pages.some(p => p.live === 2)")
        self.assertEqual(self.js(kept), "")
        self.go(page, 2)

    def test_only_the_last_three_pages_are_kept(self):
        pages = [self.publish(f"Página {number}") for number in range(6)]
        self.open(pages[0])
        self.showing(pages[0], 1)
        for page in pages[1:]:
            self.go(page)
        kept = "[...document.querySelectorAll('#stage iframe.kept')].map(f => f.dataset.page)"
        self.assertEqual(self.js(kept), pages[2:5])
        self.go(pages[2])  # a que volta deixa o lugar para a que sai
        self.assertEqual(self.js(kept + ".sort()"), sorted(pages[3:6]))

    def test_kept_page_stops_moving_and_moves_again_when_seen(self):
        page, other = self.publish("Animada", self.PACE), self.publish("Outra")
        self.open(page)
        self.showing(page, 1)
        self.go(other)
        self.assertEqual(self.paces("document.querySelector('#slot iframe.kept')")[:2], [0, 0])
        self.go(page)
        frames, moved, _ = self.paces()
        self.assertGreater(min(frames, moved), 20)

    WATCH = """window.furos = 0; window.quadros = 0; (function olha() { quadros++;
      const cheio = [...document.querySelectorAll('#slot iframe:not(.loading, .kept), #stage .offer:not([hidden])')]
        .some(n => getComputedStyle(n).opacity === '1');
      if (!cheio) furos++; requestAnimationFrame(olha); })(); 1"""

    def test_background_never_shows_through_while_the_screen_changes(self):
        """Em todo quadro da troca há alguma coisa inteira na tela: de página, para as opções, e de volta."""
        other, page = self.publish("Outra", "<p>outra"), self.offer()
        self.open(other)
        self.showing(other, 1)
        third = self.publish("Terceira", "<p>terceira")
        self.until("pages.length === 3")
        self.pause(400)  # a primeira página surge do vazio: só interessa o que vem depois
        self.js(self.WATCH)
        self.js(f"location.hash = '{third}'; 1")
        self.showing(third, 1)
        self.js(f"location.hash = '{page}'; 1")
        self.until("document.querySelector('#options .front') && !shown('slot')")
        self.click("#choices")
        self.showing(page, 1)
        self.click("#choices")
        self.until("document.querySelector('#options .front') && !document.querySelector('#options.coming')")
        self.pause(500)
        self.js(f"location.hash = '{other}'; 1")
        self.showing(other, 1)
        gaps, frames = self.js("[window.furos, window.quadros]")
        self.assertGreater(frames, 20)
        self.assertEqual(gaps, 0)

    def test_slow_page_shows_that_it_is_loading(self):
        first, second = self.publish("Primeira"), self.publish("Lenta")
        original = Handler._page

        def slow(handler, folder, address, names):
            if second in address and not names:
                time.sleep(1)
            original(handler, folder, address, names)

        self.addCleanup(setattr, Handler, "_page", original)
        Handler._page = slow
        self.open(first)
        self.showing(first, 1)
        busy = "getComputedStyle(document.getElementById('busy')).visibility === 'visible'"
        self.until("!(" + busy + ")", 1)  # se a primeira também demorou, ele ainda está apagando
        self.js(f"location.hash = '{second}'; 1")
        self.until(busy, 0.9)
        self.assertTrue(self.js(f"shown('slot').src.includes('{first}')"))  # a de antes continua na tela
        self.showing(second, 1)
        self.until("!(" + busy + ")", 1)

    def test_leaving_a_page_that_is_still_loading_never_cuts_its_request(self):
        """Cancelar no meio derruba o processo de rede do WebKit (CVE-2025-12105 na libsoup do Debian 13)."""
        first, slow, last = (self.publish(name) for name in ("Primeira", "Lenta", "Última"))
        original, ended = Handler._page, []

        def late(handler, folder, address, names):
            if slow in address and not names:
                time.sleep(0.8)
            original(handler, folder, address, names)
            if slow in address and not names:
                ended.append(address)

        self.addCleanup(setattr, Handler, "_page", original)
        Handler._page = late
        self.open(first)
        self.showing(first, 1)
        self.js(f"location.hash = '{slow}'; 1")
        self.pause(200)
        self.js(f"location.hash = '{last}'; 1")
        self.until(f"shown('slot').src.includes('{last}')", 0.5)  # a pessoa não espera pela que largou
        waiting = f"[...document.querySelectorAll('#slot iframe')].some(f => f.src.includes('{slow}'))"
        self.assertEqual((self.js(waiting), ended), (True, []))
        self.until(f"!{waiting}", 3)
        self.assertEqual(len(ended), 1)
        self.showing(last, 1)

    def test_page_brings_its_own_background_so_nothing_flashes_white(self):
        page = self.publish("Escura", "<style>body{background:#123456}</style><p>x")
        self.open(page)
        self.showing(page, 1)
        self.assertEqual(self.js("shown('slot').style.backgroundColor"), "rgb(18, 52, 86)")

    def test_list_covers_are_not_downloaded_again_when_the_list_changes(self):
        pages = [self.publish("Uma"), self.publish("Duas")]
        self.server.covers = covers = Covers(self.store)
        for page in pages:
            covers.make(page, 1)
        self.open(pages[0])
        self.until("document.querySelectorAll('#list .cover img').length === 2")
        self.js("window.capas = [...document.querySelectorAll('#list .cover img')]; 1")
        self.js(f"location.hash = '{pages[1]}'; 1")
        self.showing(pages[1], 1)
        self.assertTrue(self.js("[...document.querySelectorAll('#list .cover img')].every(i => capas.includes(i))"))

    def test_arrows_still_work_after_clicking_inside_the_option(self):
        self.offer_four()
        frame = "document.querySelector('.near iframe')"
        self.until(f"(askFrame({frame}, {{tipo: 'estado?'}}, 'estado').then(s => {{ window.ouve = s; }}), window.ouve)")
        self.js(frame + ".contentWindow.postMessage({aperta: 'ArrowRight'}, '*'); 1")
        self.until("document.querySelector('.near').dataset.key === 'b'")

    def test_keeping_the_option_seen_up_close(self):
        page = self.offer_four()
        self.click(".thumb:nth-child(3)")
        self.click("#options .main")
        self.showing(page, 2)
        self.assertEqual(self.js("current().versions.at(-1).note"), "Opção C: Letra")

    def test_adjusting_one_option_says_which_one(self):
        page = self.offer_four()
        self.assertEqual(self.text("#ask span"), "Ajustar esta")
        self.click("#ask")
        self.click("#hint-all")
        self.assertEqual(self.text("#wish-kind"), "Opção A (Riscos)")
        self.write_wish("mais volume")
        self.click("#composer .main")
        self.until("document.getElementById('requests').textContent === '1 pedido aberto'")
        self.assertEqual(
            self.store.requests(page)[0]["contexto"],
            "Vendo a opção A (Riscos), entre A (Riscos), B (Lousas), C (Letra), D (Mira)",
        )

    def test_pointing_inside_the_option_seen_up_close(self):
        page = self.offer_four()
        self.click(".thumb:nth-child(2)")
        self.click("#ask")
        self.until(
            "(document.querySelector('.near iframe').contentWindow.postMessage({titulo: 1}, '*'),"
            " !document.getElementById('composer').hidden)"
        )
        self.assertEqual(self.text("#wish-kind"), "Título")
        self.write_wish("maior")
        self.click("#composer .main")
        self.until("document.getElementById('requests').textContent === '1 pedido aberto'")
        wish = self.store.requests(page)[0]
        self.assertEqual((wish["seletor"], wish["opcao"]), ("body > h1", "b"))
        self.assertTrue(wish["contexto"].startswith("Vendo a opção B (Lousas), entre "), wish["contexto"])

    STROKE = """for (const [tipo, x, y] of [['pointerdown', 200, 150], ['pointermove', 260, 190], ['pointerup', 260, 190]])
      document.getElementById('ink').dispatchEvent(new PointerEvent(tipo, {clientX: x, clientY: y, pointerId: 1, bubbles: true})); 1"""

    def test_drawing_and_writing_happen_in_the_same_box(self):
        page = self.publish("Loja", self.TOOLS)
        self.open(page)
        self.showing(page, 1)
        self.click("#ask")
        self.click("#hint-draw")
        self.assertEqual(self.text("#wish-kind"), "A página toda")
        self.assertTrue(self.js("document.getElementById('wish-undo').hidden"))
        self.write_wish("aqui")
        self.js(self.STROKE)
        self.js(self.STROKE)
        self.assertEqual(self.js("document.querySelectorAll('#ink path').length"), 2)
        self.assertFalse(self.js("document.getElementById('composer').hidden"), "a caixa some ao desenhar")
        self.click("#wish-undo")
        self.assertEqual(self.js("document.querySelectorAll('#ink path').length"), 1)
        self.click("#wish-cancel")
        self.assertEqual(self.js("document.querySelectorAll('#ink path').length"), 0)
        self.click("#toast-act")
        self.assertEqual(
            self.js("[document.querySelectorAll('#ink path').length, document.getElementById('wish').value]"),
            [1, "aqui"],
        )

    def test_a_drawing_alone_can_be_sent(self):
        page = self.publish("Loja", self.TOOLS)
        self.open(page)
        self.showing(page, 1)
        self.click("#ask")
        self.click("#hint-draw")
        self.js(self.STROKE)
        self.click("#composer .main")
        self.until("document.getElementById('requests').textContent === '1 pedido aberto'")
        self.assertEqual(self.store.requests(page)[0]["pedido"], "Veja o desenho na foto")

    def test_saved_requests_have_a_send_button_in_the_bar(self):
        page = self.publish("Loja", self.TOOLS)
        self.open(page)
        self.showing(page, 1)
        self.listen()
        self.assertTrue(self.js("document.getElementById('send').hidden"))
        self.pick()
        self.write_wish("menor")
        self.click("#wish-more")
        self.until("!document.getElementById('send').hidden")
        self.assertIn("ou envie", self.text("#hint span"))
        self.click("#hint-all")
        self.assertEqual(self.text("#composer .main"), "Enviar 2")
        self.click("#wish-cancel")
        self.click("#send")
        self.until("document.getElementById('requests').textContent === '1 pedido aberto'")
        self.assertEqual([item["pedido"] for item in self.store.requests(page)], ["menor"])
        self.assertTrue(self.js("document.getElementById('send').hidden"))

    def test_wrong_click_can_be_picked_again_without_losing_the_text(self):
        page = self.publish("Loja", self.TOOLS)
        self.open(page)
        self.showing(page, 1)
        self.listen()
        self.pick()
        self.assertEqual(self.text("#ask span"), "Pedir mudança")
        self.write_wish("menor")
        self.click("#wish-again")
        self.assertEqual(
            self.js(
                "[picking, document.getElementById('composer').hidden, document.querySelector('#ask span').textContent]"
            ),
            [True, True, "Cancelar"],
        )
        self.page_does("clica")
        self.until("!document.getElementById('composer').hidden")
        self.assertEqual(self.js("document.getElementById('wish').value"), "menor")

    def rewrite(self, text, key="Enter"):
        self.click("#menu li button:nth-of-type(2)")
        self.js(
            f"{{const f = document.querySelector('#menu textarea'); f.value = {json.dumps(text)};"
            f"f.dispatchEvent(new KeyboardEvent('keydown', {{key: '{key}', bubbles: true, cancelable: true}})); 1}}"
        )

    def test_queued_requests_can_be_edited(self):
        page = self.publish("Loja", self.TOOLS)
        self.open(page)
        self.showing(page, 1)
        self.listen()
        self.pick()
        self.write_wish("menor")
        self.click("#wish-more")
        self.until("!document.getElementById('send').hidden")
        self.click("#requests")
        self.rewrite("nada disso", "Escape")
        self.assertIn("menor", self.text("#menu"))
        self.rewrite("bem menor")
        self.assertIn("bem menor", self.text("#menu"))
        self.click("#menu > button")
        self.until("document.getElementById('requests').textContent === '1 pedido aberto'")
        self.click("#requests")
        self.rewrite("bem menor e cinza")
        self.until("document.getElementById('menu').textContent.includes('bem menor e cinza')")
        item = self.store.requests(page)[0]
        self.assertEqual((item["pedido"], item["seletor"]), ("bem menor e cinza", "#alvo"))
        self.store.take_requests(page)
        self.until("document.getElementById('menu').textContent.includes('Com o Claude')")
        self.assertEqual(
            self.js("[...document.querySelectorAll('#menu li button')].map(b => b.textContent)"), ["Descartar"]
        )

    def test_live_update_does_not_close_an_edit(self):
        page = self.publish("Loja")
        self.store.ask(page, 1, [{"pedido": "um"}])
        self.open(page)
        self.showing(page, 1)
        self.click("#requests")
        self.click("#menu li button:nth-of-type(2)")
        self.js("document.querySelector('#menu textarea').value = 'pela metade'; 1")
        self.publish("Loja", page_id=page, base=1)
        self.showing(page, 2)
        self.assertEqual(self.js("document.querySelector('#menu textarea')?.value"), "pela metade")

    def test_done_requests_are_folded_away(self):
        page = self.publish("Loja")
        self.store.ask(page, 1, [{"pedido": "um"}, {"pedido": "dois"}, {"pedido": "três"}])
        self.publish("Loja", page_id=page, base=1)
        self.store.finish(page, [1, 2])
        self.open(page)
        self.showing(page, 2)
        self.click("#requests")
        seen = (
            "[...document.querySelectorAll('#menu li p')].filter(p => p.checkVisibility()).map(p => p.firstChild.data)"
        )
        self.assertEqual(self.js(seen), ["três"])
        self.assertEqual(self.text("#menu summary"), "Últimos 2 feitos")
        self.click("#menu summary")
        self.assertEqual(self.js(seen), ["três", "dois", "um"])

    def test_only_done_requests_show_at_once(self):
        """Sem pedido aberto não há o que tirar da frente: nem dobra, nem linha separando nada."""
        page = self.publish("Loja")
        self.store.ask(page, 1, [{"pedido": "um"}, {"pedido": "dois"}])
        self.store.finish(page, [1, 2])
        self.open(page)
        self.showing(page, 1)
        self.click("#requests")
        self.assertEqual(
            self.js("[...document.querySelectorAll('#menu li p')].map(p => p.firstChild.data)"), ["dois", "um"]
        )
        self.assertTrue(self.js("[...document.querySelectorAll('#menu li p')].every(p => p.checkVisibility())"))
        self.assertEqual(self.js("document.querySelectorAll('#menu details, #menu hr').length"), 0)
        borders = "[...document.querySelectorAll('#menu *')].filter(n => parseFloat(getComputedStyle(n).borderTopWidth)).length"
        self.assertEqual(self.js(borders), 0)

    def test_box_moves_only_with_a_decided_drag_on_its_title(self):
        page = self.publish("Loja", self.TOOLS)
        self.open(page)
        self.showing(page, 1)
        self.click("#ask")
        self.click("#hint-all")
        drag = """(alvo, dx) => { const alca = document.querySelector(alvo), c = document.getElementById('composer');
          const antes = c.getBoundingClientRect().left, {left, top} = alca.getBoundingClientRect();
          for (const [tipo, x] of [['pointerdown', 0], ['pointermove', dx], ['pointerup', dx]])
            alca.dispatchEvent(new PointerEvent(tipo, {clientX: left + 4 + x, clientY: top + 4, pointerId: 1, bubbles: true}));
          return Math.round(c.getBoundingClientRect().left - antes); }"""
        moved = self.js(f"[['#composer .top', 4], ['#wish', -60], ['#composer .top', -60]].map(a => ({drag})(...a))")
        self.assertEqual(moved, [0, 0, -60])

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

    def test_memory_also_answers_in_english(self):
        body = "<script>addEventListener('slate', ({detail}) => detail.save('times', (detail.read('times') ?? 0) + 1))</script>"
        path = self.tmp / "m.html"
        path.write_text(f"<!doctype html><html data-memory><title>Memory</title>{body}", "utf-8")
        page = self.store.publish(path)[0]["id"]
        self.open(page)
        limit = time.monotonic() + 5
        while time.monotonic() < limit and not self.store.memory(page):
            self.pause(50)
        self.assertEqual(self.store.memory(page)["valores"], {"times": 1})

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

    def test_memory_that_comes_late_is_not_erased(self):
        """Com a máquina ocupada a resposta demora. A página não pode seguir como se não houvesse nada guardado."""
        page = self.publish(
            "Lista",
            "<input id=nome><script>document.documentElement.dataset.memoria = '';"
            "addEventListener('slate', ({detail}) => detail.guardar('vezes', (detail.ler('vezes') || 0) + 1))</script>",
        )
        self.publish("Outra")
        self.store.remember(page, {"campos": [{"onde": "#nome", "valor": "Ana"}], "valores": {"vezes": 7}})
        self.open(self.store.overview()[0]["id"])
        self.js(
            "const real = fetch; globalThis.fetch = async (...asked) => { if (String(asked[0]).endsWith('/memoria')"
            " && !asked[1]) await new Promise(done => setTimeout(done, 900)); return real(...asked); }; 1"
        )
        self.js(f"location.hash = '{page}'; 1")
        self.showing(page, 1)
        self.pause(1800)
        self.assertEqual(self.store.memory(page)["valores"], {"vezes": 8})
        self.assertEqual(self.store.memory(page)["campos"], [{"onde": "#nome", "valor": "Ana"}])

    def test_two_questions_to_the_same_page_get_their_own_answers(self):
        page = self.publish("Painel")
        self.open(page)
        self.showing(page, 1)
        self.js(
            "Promise.all([askFrame(shown('slot'), {tipo: 'retrato?'}, 'retrato', 2000), "
            "askFrame(shown('slot'), {tipo: 'estado?'}, 'estado')]).then(all => { window.vieram = all.map(Boolean); }); 1"
        )
        self.until("window.vieram")
        self.assertEqual(self.js("window.vieram"), [True, True])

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
        self.open_trash(1)
        self.assertIn("Apagada ontem", self.text("#trash-list li"))
        self.click("#trash-list .recover")
        self.showing(gone, 1)
        self.assertFalse(self.js("document.getElementById('trash-box').open"))

    def open_trash(self, count):
        self.click("#trash")
        self.until(f"document.querySelectorAll('#trash-list li').length === {count}")

    def test_trash_erases_only_after_confirming(self):
        kept, first, second = (self.publish(title) for title in ("Fica", "Primeira", "Segunda"))
        self.store.delete(first)
        self.store.delete(second)
        self.open(kept)
        self.showing(kept, 1)
        self.open_trash(2)
        erase = f"#trash-list [data-page='{first}'] "
        self.click(erase + ".erase")
        self.assertEqual(self.text(erase + "small"), "Não dá para desfazer")
        self.click(erase + ".sure .cancel")
        self.pause(200)
        self.assertEqual(len(self.store.trash()), 2)
        self.click(erase + ".erase")
        self.click(erase + ".sure .danger")
        self.until("document.querySelectorAll('#trash-list li').length === 1")
        self.assertEqual([page["id"] for page in self.store.trash()], [second])
        self.assertTrue(self.js("document.getElementById('trash-box').open"))

    def test_emptying_the_trash_spares_what_was_not_on_the_screen(self):
        kept, late, *gone = (self.publish(title) for title in ("Fica", "Depois", "Uma", "Outra"))
        for page in gone:
            self.store.delete(page)
        self.open(kept)
        self.showing(kept, 1)
        self.open_trash(2)
        self.store.delete(late)  # outra sessão apagou enquanto a lixeira estava aberta
        self.click("#trash-empty")
        self.assertEqual(len(self.store.trash()), 3)
        self.click("#trash-box footer .sure .danger")
        self.until("!document.querySelector('#trash-list li')")
        self.assertEqual([page["id"] for page in self.store.trash()], [late])

    def test_trash_is_reachable_with_no_page_left(self):
        page = self.publish("Única")
        self.store.delete(page)
        self.open()
        self.until("!document.getElementById('empty-trash').hidden")
        self.click("#empty-trash")
        self.until("document.querySelector('#trash-list li')")
        self.click("#trash-list .recover")
        self.showing(page, 1)

    def test_help_opens_without_any_page(self):
        self.open()
        self.js("shortcut('ajuda'); 1")
        self.assertTrue(self.js("document.getElementById('help').open"))

    def test_text_cut_in_the_middle_of_an_emoji_still_goes(self):
        page = self.publish("Loja", self.AREA.replace(">900<", ">" + "a" * 299 + "😀 fim<"))
        self.open(page)
        self.showing(page, 1)
        self.choose("#alvo", 90, 20)
        self.write_wish("menor")
        self.click("#composer .main")
        self.until("document.getElementById('requests').textContent === '1 pedido aberto'")
        self.assertTrue(self.store.requests(page)[0]["trecho"].startswith("aaa"))

    # um menu de três telas, um aviso que só um botão abre e uma barra de estados
    SCREENS = """<style>body{margin:0;background:#111}button{display:block;height:30px;width:120px}</style><nav id=menu></nav>
      <main id=tela></main><button id=avisar aria-pressed=false>Mostrar aviso detalhado do produto que não é tela alguma</button>
      <div id=estados><button aria-pressed=true>Normal</button><button aria-pressed=false>Sem mouse</button></div><script>
      let aberta = 'Um', aviso = '', sem = '';
      const mostra = () => { menu.innerHTML = ['Um', 'Dois', 'Três'].map(n =>
        '<button class="' + (n === aberta ? 'on' : '') + '">' + n + '</button>').join('');
        tela.innerHTML = '<h1 style="color:#fff">' + aberta + aviso + sem + '</h1>'; }; mostra();
      menu.onclick = e => { aberta = e.target.textContent; aviso = ''; mostra(); };
      avisar.onclick = () => { aviso = ' com aviso'; mostra(); };
      estados.onclick = e => { sem = e.target.textContent === 'Normal' ? '' : ' sem';
        for (const b of estados.children) b.ariaPressed = String(b === e.target); mostra(); };
      addEventListener('message', ({data}) => { if (data.aperta) document.querySelector(data.aperta).click(); });</script>"""

    def open_save(self, page):
        self.click("#more")
        self.js(
            "[...document.querySelectorAll('#menu button')].find(b => b.textContent.startsWith('Salvar')).click(); 1"
        )
        self.until("document.getElementById('save-box').open")
        self.until("!document.getElementById('save-go').disabled && !document.querySelector('#save-list .wait')", 40)

    def shots(self):
        return self.js(
            "[...document.querySelectorAll('#save-list li')].map(n => [n.querySelector('span').textContent, n.querySelector('input').checked])"
        )

    def saving_at(self, name):
        home = self.tmp / name
        (home / "Downloads").mkdir(parents=True)
        with mock.patch.dict(os.environ, {"HOME": str(home), "XDG_CONFIG_HOME": str(home)}):
            self.server.stop()
            self.server = slate.Server(self.store).start()
            self.addCleanup(self.server.stop)
        return home / "Downloads"

    def test_person_picks_the_screens_that_go_to_the_file(self):
        folder, page = self.saving_at("casa"), self.publish("Produto", self.SCREENS)
        self.open(page)
        self.showing(page, 1)
        self.open_save(page)
        self.assertEqual(self.shots(), [["Um", True], ["Dois", True], ["Três", True], ["Sem mouse", False]])
        self.assertEqual(self.text("#save-go"), "Salvar 3 telas")
        press = "[...document.querySelectorAll('#save-list section:nth-of-type(%d) header button')].at(%d).click(); 1"
        self.js(press % (1, 1))
        self.assertTrue(self.js("document.getElementById('save-go').disabled"))
        self.js(press % (2, 0))
        self.assertEqual([on for _, on in self.shots()], [False, False, False, True])
        self.js(press % (1, 0))
        self.assertEqual(self.text("#save-go"), "Salvar 4 telas")
        self.click("#save-list li:nth-child(2) .only")
        self.assertEqual([on for _, on in self.shots()], [False, True, False, False])
        self.click("#save-list li:nth-child(1) input")
        self.click("#save-go")
        self.until("!document.getElementById('save-box').open", 20)
        self.assertEqual(self.text("#toast-text"), "PDF salvo em Downloads")
        [saved] = folder.iterdir()
        pages = subprocess.run(["pdfinfo", saved], capture_output=True, text=True).stdout
        self.assertRegex(pages, r"Pages: +2\n")
        self.until_no_portrait()

    def until_no_portrait(self):
        """O retrato é daquele instante e vai embora com a caixa. As telas dos menus ficam, para a próxima vez."""
        limit, portraits = time.monotonic() + 5, lambda: list((self.store.root / ".telas").glob("*/r*"))
        while portraits() and time.monotonic() < limit:
            self.pause(50)
        self.assertEqual(portraits(), [])
        self.assertTrue(list((self.store.root / ".telas").glob("*/1.png")))

    def test_screen_the_menus_do_not_show_can_be_added(self):
        page = self.publish("Produto", self.SCREENS)
        self.open(page)
        self.showing(page, 1)
        self.open_save(page)
        self.click("#save-more")
        self.assertFalse(self.js("document.getElementById('save-box').open"))
        self.js("shown('slot').contentWindow.postMessage({aperta: '#avisar'}, '*'); 1")
        self.pause(100)
        self.click("#catch-add")
        self.until("document.querySelectorAll('#save-list li').length === 5")
        self.assertIn(["Um, outra", True], self.shots())
        self.assertTrue(self.js("document.getElementById('save-box').open && document.getElementById('catch').hidden"))
        self.until("!document.querySelector('#save-list .wait')", 20)
        self.click("#save-close")
        self.until_no_portrait()

    def test_page_without_menu_saves_what_is_on_the_screen(self):
        folder, page = self.saving_at("casa"), self.publish("Relatório", "<h1>Texto que se procura</h1>")
        self.open(page)
        self.showing(page, 1)
        self.open_save(page)
        self.assertEqual(self.shots(), [["Relatório", True]])
        self.click("#save-go")
        self.until("!document.getElementById('save-box').open", 20)
        [saved] = folder.iterdir()
        found = subprocess.run(["pdftotext", saved, "-"], capture_output=True, text=True).stdout
        self.assertIn("Texto que se procura", found)  # texto de verdade, não uma foto dele

    def test_cover_that_did_not_come_is_asked_again(self):
        page = self.publish("Loja", "<h1>Capa</h1>")
        self.server.covers = covers = Covers(self.store)
        covers.path(page, 1).write_bytes(b"pela metade")
        self.open(page)
        self.until("document.querySelector('#list .cover img')")
        self.pause(300)
        broken = "[...document.querySelectorAll('#list .cover img')].some(i => i.checkVisibility() && !i.naturalWidth)"
        self.assertFalse(self.js(broken), "o ícone de imagem quebrada apareceu")
        covers.make(page, 1)
        self.until(
            "document.querySelector('#list .cover img').naturalWidth && !document.querySelector('#list .cover img').hidden"
        )

    def test_page_goes_whole_in_one_html(self):
        folder, page = self.saving_at("casa"), self.publish("Produto", self.SCREENS)
        self.open(page)
        self.showing(page, 1)
        self.open_save(page)
        self.click("#save-kind [value=html]")
        self.assertEqual(self.text("#save-go"), "Salvar HTML")
        self.assertFalse(self.js("document.getElementById('save-list').checkVisibility()"))
        self.click("#save-go")
        self.until("!document.getElementById('save-box').open", 20)
        self.assertEqual(self.text("#toast-text"), "HTML salvo em Downloads")
        self.assertEqual([path.suffix for path in folder.iterdir()], [".html"])

    def test_link_out_can_ask_before_opening(self):
        """Windows e Mac não dizem se foi a pessoa que clicou."""
        self.open(self.publish("Loja", "<p>Oi</p>"))
        self.js("askLink('https://exemplo.com/" + "a" * 90 + "'); 1")
        text = self.js("document.getElementById('toast-text').textContent")
        self.assertTrue(text.startswith("Abrir https://exemplo.com/aaa") and text.endswith("… no navegador?"), text)
        self.assertEqual(self.js("document.getElementById('toast-act').textContent"), "Abrir")

    def test_language_changes_in_the_help_and_is_remembered(self):
        page = self.publish("Loja", self.AREA)
        self.open(page)
        self.showing(page, 1)
        self.assertEqual(self.js("document.documentElement.lang"), "pt")
        self.click("#help-open")
        self.assertEqual(self.text("#language [aria-pressed=true]"), "Português")
        self.click("#language [value=en]")
        self.until("document.documentElement.lang === 'en' && pages")
        self.showing(page, 1)
        self.assertEqual((self.text("#ask span"), self.text("#list h2")), ("Ask for a change", "Today"))
        self.choose("#alvo", 90, 120)  # a página também: o que ela diz do elemento vem no idioma da pessoa
        self.assertEqual(self.text("#wish-status"), "No session waiting")
        self.assertEqual((self.store.root / ".idioma").read_text("utf-8"), "en")
        self.click("#wish-cancel")
        self.click("#language [value=pt]")
        self.until("document.documentElement.lang === 'pt' && pages")
        self.assertEqual(self.text("#ask span"), "Pedir mudança")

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
        new MouseEvent('click', {bubbles: true, cancelable: true, ctrlKey: data.ctrl, clientX: data.x, clientY: data.y}));
        if (data.solta) { document.body.dispatchEvent(new KeyboardEvent('keyup', {key: 'Control', bubbles: true}));
          document.querySelector('#area').dispatchEvent(new PointerEvent('pointermove', {bubbles: true})); } });</script>"""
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
        self.js("shown('slot').contentWindow.postMessage({solta: 1}, '*'); 1")
        self.pause(250)
        self.assertEqual(
            self.js(
                "[picking, document.getElementById('composer').hidden, document.getElementById('hint-done').hidden]"
            ),
            [True, True, False],
            "soltar o Ctrl não pode obrigar a escrever",
        )
        self.click("#hint-done")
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

    TABS = (
        """<style>[hidden]{display:none}</style><nav><button id=dpi aria-current=page>DPI</button><button id=macros>Macros</button></nav>
      <section id=a><h2>Sensibilidade</h2></section><section id=b hidden><h3>Gravar</h3></section><script>
      for (const [botao, abre, fecha] of [[dpi, a, b], [macros, b, a]]) botao.onclick = () => {
        abre.hidden = false; fecha.hidden = true;
        for (const item of [dpi, macros]) item.toggleAttribute('aria-current', item === botao); };</script>"""
        + AREA
    )

    def test_one_request_gathers_elements_from_several_screens(self):
        page = self.publish("Mouse", self.TABS)
        self.open(page)
        self.showing(page, 1)
        self.click("#ask")
        self.pause(60)
        self.click_in_page("#a h2", ctrl=True)
        self.until("document.getElementById('hint').textContent.startsWith('1 escolhido.')")
        self.click_in_page("#macros")  # sem Ctrl, o clique é da página: troca de aba
        self.click_in_page("#b h3", ctrl=True)
        self.until("document.getElementById('hint').textContent.startsWith('2 escolhidos em 2 telas')")
        self.assertTrue(self.js("document.getElementById('composer').hidden"))
        self.click("#hint-done")
        self.until("!document.getElementById('composer').hidden")
        self.assertEqual(self.text("#composer label"), "Sensibilidade, Gravar")
        self.write_wish("mesmo tamanho de título")
        self.click("#composer .main")
        self.until("document.getElementById('requests').textContent === '1 pedido aberto'")
        sent = self.store.requests(page)[0]
        self.assertEqual(
            [(item["seletor"], item["tela"], item["trecho"]) for item in (sent, *sent["mais"])],
            [("#a > h2", "DPI", "Sensibilidade"), ("#b > h3", "Macros", "Gravar")],
        )

    LAYOUT = """<!doctype html><title>x</title><style>body{margin:0;background:#111}*{box-sizing:border-box}
      main{position:relative;height:500px} main>*{position:absolute;margin:0} #menu{left:0;top:0;width:100px;height:500px;background:#222}
      #lista{left:200px;top:100px;width:80px;height:40px} #cartao{left:320px;top:100px;width:200px;height:200px;background:#222;padding:40px}
      #coberto{left:200px;top:300px} #capa{left:190px;top:290px;width:120px;height:80px;background:#333}</style>
      <main><nav id=menu>Botões</nav><h1 id=coberto>Coberto</h1><div id=capa><span></span></div>
      <button id=lista aria-pressed=true>900</button><section id=cartao><p>Painel</p></section></main><script>
      addEventListener('message', ({data}) => { if (data.ponto) document.elementFromPoint(...data.ponto).dispatchEvent(
        new MouseEvent('click', {bubbles: true, cancelable: true, clientX: data.ponto[0], clientY: data.ponto[1]})); });</script>"""

    def ask_at(self, page, x, y):
        self.click("#ask")
        self.pause(60)
        self.js(f"shown('slot').contentWindow.postMessage({{ponto: [{x}, {y}]}}, '*'); 1")
        self.until("!document.getElementById('composer').hidden")
        kind = self.text("#wish-kind")
        self.write_wish("cara?")
        self.click("#composer .main")
        self.until("document.getElementById('composer').hidden && document.getElementById('requests').textContent")
        self.until(f"pages.find(p => p.id === '{page}').pedidos.length")
        wish = self.store.requests(page)[-1]
        self.store.dismiss(page, wish["n"])
        return kind, wish

    def test_click_on_nothing_picks_the_empty_space(self):
        page = self.publish("Vão", self.LAYOUT)
        self.open(page)
        self.showing(page, 1)
        kind, wish = self.ask_at(page, 150, 120)
        self.assertEqual((kind, wish["especie"]), ("Espaço vazio", "Espaço vazio"))
        self.assertTrue(wish["medida"].startswith("100×500 em x 100, y 0"), wish["medida"])
        self.assertIn("100 px de largura, entre “Botões” à esquerda e “900” à direita", wish["lugar"])
        self.assertIn("ligado: 900", wish["contexto"])
        self.assertNotIn("Coberto", wish["contexto"], "título que está atrás de outra coisa não situa ninguém")

    def test_click_on_the_padding_of_a_card_still_picks_the_card(self):
        page = self.publish("Vão", self.LAYOUT)
        self.open(page)
        self.showing(page, 1)
        kind, wish = self.ask_at(page, 330, 110)
        self.assertEqual((kind, wish["seletor"], wish["lugar"]), ("Área", "#cartao", ""))

    REGION = """<!doctype html><title>x</title><style>body{margin:0}#m *{position:absolute;left:20px;width:120px;height:30px;margin:0}</style>
      <div id=m><button id=programa style="top:20px">Programa</button><button id=ajuda style="top:60px">Ajuda</button>
      <p id=longe style="top:300px">Longe</p></div><div inert style="position:absolute;left:200px;top:20px"><button id=desligado>Desligado</button></div>
      <script>addEventListener('message', ({data}) => { for (const [tipo, x, y] of data.passos || []) document.elementFromPoint(x, y).dispatchEvent(
        new PointerEvent(tipo, {bubbles: true, cancelable: true, clientX: x, clientY: y, button: tipo === 'pointermove' ? -1 : 0})); });</script>"""

    def gesture(self, page, steps):
        self.open(page)
        self.showing(page, 1)
        self.click("#ask")
        self.pause(60)
        self.js(f"shown('slot').contentWindow.postMessage({{passos: {json.dumps(steps)}}}, '*'); 1")
        self.until("!document.getElementById('composer').hidden")
        self.assertNotIn("““", self.text("#composer label"))
        self.write_wish("alinhar")
        self.click("#composer .main")
        self.until("document.getElementById('requests').textContent === '1 pedido aberto'")
        return self.store.requests(page)[0]

    def test_dragging_around_things_picks_the_region(self):
        steps = [["pointerdown", 10, 10], ["pointermove", 100, 60], ["pointermove", 160, 100], ["pointerup", 160, 100]]
        wish = self.gesture(self.publish("Região", self.REGION), steps)
        self.assertEqual((wish["especie"], wish["seletor"]), ("Região", "#m"))
        self.assertEqual(wish["lugar"], "contém: “Programa” (#programa); “Ajuda” (#ajuda)")
        self.assertEqual(wish["medida"], "150×90 em x 10, y 10")

    def test_what_the_page_switched_off_can_be_picked(self):
        wish = self.gesture(self.publish("Desligado", self.REGION), [["pointerdown", 210, 30], ["pointerup", 210, 30]])
        self.assertEqual((wish["especie"], wish["seletor"]), ("Botão", "#desligado"))

    ASKED = """<style>ul{display:grid;gap:20px;margin:40px;width:300px}</style>
      <ul id=lista><li>Um</li><li>Dois</li></ul><script>addEventListener('message', ({data}) => {
      if (data.teste === 'vao') parent.postMessage({retrato: [getComputedStyle(lista).rowGap]}, '*'); });</script>"""

    def asked(self):
        page = self.publish("Lista", self.ASKED)
        self.open(page)
        self.showing(page, 1)
        self.listen()
        self.store.question(page, "Qual espaço?", ["Mais junto", "Como está"], ["#lista{gap:4px}", ""], "#lista")
        self.until("!document.getElementById('question').hidden")
        return page

    def seen_gap(self):
        self.pause(60)
        return self.page_does("vao")[0]

    def test_question_shows_each_answer_on_the_page_before_choosing(self):
        page = self.asked()
        self.assertEqual(self.text("#question-text"), "Qual espaço?")
        self.assertNotEqual(self.js("document.activeElement.closest('#question')?.id"), "question", "não rouba o foco")
        first = "document.querySelector('#question-answers button')"
        self.js(first + ".dispatchEvent(new PointerEvent('pointerenter')); 1")
        self.assertEqual(self.seen_gap(), "4px")
        self.js(first + ".dispatchEvent(new PointerEvent('pointerleave')); 1")
        self.assertEqual(self.seen_gap(), "20px")
        self.click("#question-answers button")
        self.until("document.getElementById('question').hidden")
        self.until("document.getElementById('toast-text').textContent.startsWith('Resposta guardada')")
        self.assertEqual(self.seen_gap(), "4px", "o que ele escolheu fica à vista até a versão nova")
        answer = self.store.take_requests(page)[0]
        self.assertEqual(
            (answer["tipo"], answer["pedido"], answer["css"]), ("resposta", "Mais junto", "#lista{gap:4px}")
        )
        self.assertTrue(self.js("document.getElementById('requests').hidden"), "resposta não é pedido")

    def test_chosen_answer_stays_on_the_page_when_the_news_arrives_before_the_reply(self):
        original = Actions.responder

        def late(actions, page_id, data):
            result = original(actions, page_id, data)
            time.sleep(0.8)  # o acervo já mudou, e a janela fica sabendo por outro caminho
            return result

        self.addCleanup(setattr, Actions, "responder", original)
        Actions.responder = late
        self.asked()
        self.click("#question-answers button")
        self.until("document.getElementById('question').hidden", 0.7)
        self.assertEqual(self.seen_gap(), "4px")
        self.until("document.getElementById('toast-text').textContent.startsWith('Resposta guardada')")
        self.assertEqual(self.seen_gap(), "4px")

    def test_question_can_wait_and_be_answered_in_words(self):
        page = self.asked()
        self.press("Escape")
        self.until("document.getElementById('question').hidden && !document.getElementById('asked').hidden")
        self.store.ask(page, 1, [{"pedido": "outra coisa"}])  # algo muda na página: a guardada não volta sozinha
        self.until("!document.getElementById('requests').hidden")
        self.assertTrue(self.js("document.getElementById('question').hidden"))
        self.click("#asked")
        self.until("!document.getElementById('question').hidden")
        self.js("document.getElementById('question-own').value = 'no meio'; 1")
        self.click("#question-send")
        self.until(f"!pages.find(p => p.id === '{page}').question")
        self.assertEqual(self.store.requests(page)[-1]["pedido"], "no meio")

    def test_question_waits_while_the_person_is_asking(self):
        page = self.publish("Lista", self.ASKED)
        self.open(page)
        self.showing(page, 1)
        self.click("#ask")
        self.click("#hint-all")
        self.store.question(page, "Qual?", ["Um", "Dois"])
        self.until(f"pages.find(p => p.id === '{page}').question")
        self.pause(400)
        self.assertEqual(self.js("getComputedStyle(document.getElementById('question')).display"), "none")
        self.click("#wish-cancel")
        self.until("getComputedStyle(document.getElementById('question')).display !== 'none'")

    def test_question_on_another_page_only_warns(self):
        other = self.publish("Outra", self.ASKED)
        page = self.publish("Lista", self.ASKED)
        self.open(page)
        self.showing(page, 1)
        self.store.question(other, "Qual?", ["Um", "Dois"])
        self.until("document.getElementById('toast-text').textContent === 'Pergunta em Outra'")
        self.assertTrue(self.js("document.getElementById('question').hidden"))
        self.assertIn("Pergunta", self.text("#list small .asks"))
        self.click("#toast-act")
        self.showing(other, 1)
        self.until("!document.getElementById('question').hidden")

    def test_request_can_go_to_the_session_of_another_page(self):
        other, page = self.publish("Ícone"), self.publish("Mouse", self.TOOLS)
        self.open(page)
        self.showing(page, 1)
        self.listen()
        with self.store.listen(other):
            self.until(f"pages.find(p => p.id === '{other}').ouvindo")
            self.pick()
            self.click("#wish-to")
            self.assertEqual(self.text("#menu"), "Esta páginaÍconeEsperando")
            self.click("#menu button:nth-child(2)")
            self.assertEqual(self.text("#wish-status"), "Para “Ícone”")
            self.click("#composer .main")
            self.until("document.getElementById('toast-text').textContent === 'Enviado para a sessão de “Ícone”'")
        self.assertEqual(self.store.requests(page), [])
        sent = self.store.requests(other)[0]
        self.assertEqual((sent["pedido"], sent["seletor"], sent["origem"]["id"]), ("", "#alvo", page))
        self.js(f"location.hash = '{other}'; 1")
        self.showing(other, 1)
        self.click("#requests")
        self.assertIn("Veio de “Mouse”", self.text("#menu"))

    def test_sidebar_slides_together_with_the_page(self):
        self.open(self.publish("Uma"))
        self.until("shown('slot')")
        self.js("setSide(true); 1")
        self.pause(500)
        self.js("""window.passos = []; setSide(false);
          (function olha() { const b = id => document.getElementById(id).getBoundingClientRect();
            passos.push(b('slot').left + b('slot').width / 2);
            if (passos.length < 25) requestAnimationFrame(olha); })(); 1""")
        self.until("passos.length === 25")
        middles = self.js("passos")
        self.assertEqual(middles, sorted(middles, reverse=True), "o conteúdo voltou no meio do caminho")

    def test_list_tells_what_is_waiting_for_the_person(self):
        page, other = self.publish("Mouse"), self.publish("Outra")
        self.store.ask(page, 1, [{"pedido": "um"}, {"pedido": "dois"}])
        self.open(other)
        row = f"#list a[href='#{page}']"
        self.until(f"document.querySelector({json.dumps(row)})")
        self.assertEqual(self.text(row + " small b"), "2")
        self.assertIsNone(self.js("document.querySelector('.live') && 1"))
        with self.store.listen(page):
            self.until(f"document.querySelector({json.dumps(row + ' .live')})")
        self.store.question(page, "Qual?", ["Um", "Dois"])
        self.until(f"document.querySelector({json.dumps(row + ' small b')}).textContent === 'Pergunta'")

    def test_choosing_a_page_does_not_rebuild_the_list(self):
        """Refazer a lista prendia a janela bem no começo da animação, e mais a cada página nova."""
        pages = [self.publish(f"Página {number}") for number in range(5)]
        self.open(pages[0])
        self.showing(pages[0], 1)
        self.publish("Página 3", page_id=pages[3], base=1)
        self.until("document.querySelectorAll('#list .new').length === 1")
        self.js("window.linhas = [...document.querySelectorAll('#list li')]; 1")
        self.go(pages[3], 2)
        self.assertTrue(self.js("linhas.every((line, place) => line === document.querySelectorAll('#list li')[place])"))
        lit = "[...document.querySelectorAll('#list [aria-current]')].map(a => a.hash.slice(1)).join()"
        self.assertEqual(self.js(lit), pages[3])
        self.assertEqual(self.js("document.querySelectorAll('#list .new, #list a[aria-label]').length"), 0)
        self.assertEqual(
            self.js("document.getElementById('here').offsetTop"),
            self.js("document.querySelector('#list [aria-current]').parentElement.offsetTop"),
        )
        self.store.ask(pages[1], 1, [{"pedido": "x"}])
        self.until("document.querySelector('#list small b')")  # o que muda na linha continua aparecendo
        self.assertEqual(self.js(lit), pages[3])

    def test_highlight_slides_to_the_chosen_page(self):
        first, second = self.publish("Primeira"), self.publish("Segunda")
        self.open(second)
        self.js("setSide(true); 1")
        spot = "Math.round(document.getElementById('here').getBoundingClientRect().top)"
        self.until("document.querySelector('#list [aria-current]')")
        self.pause(300)
        before = self.js(spot)
        self.js(f"location.hash = '{first}'; 1")
        self.until("document.querySelector('#list [aria-current] span').textContent === 'Primeira'")
        target = self.js(
            "Math.round(document.querySelector('#list [aria-current]').parentElement.getBoundingClientRect().top)"
        )
        self.assertLess(before, target)
        self.assertLess(self.js(spot), target, "o destaque pulou em vez de deslizar")
        self.until(f"{spot} === {target}")

    def test_whole_page_can_be_handed_over_from_its_menu(self):
        page, other = self.publish("Mouse"), self.publish("Ícone")
        self.open(other)
        self.until("document.querySelectorAll('#list a').length === 2")
        self.click(f"#list li:has(a[href='#{page}']) button")
        for number, comment in enumerate(("", "olha os botões")):
            if number:
                self.click(f"#list li:has(a[href='#{page}']) button")
            self.click("#menu button")
            self.assertEqual(self.text("#menu"), "Mandar para a sessão deÍcone")
            self.click("#menu button")
            self.js(f"document.querySelector('#menu textarea').value = {json.dumps(comment)}; 1")
            self.click("#menu > button")
            self.until(f"pages.find(p => p.id === '{other}').pedidos.length === {number + 1}")
        self.assertTrue(self.text("#toast-text").startswith("Guardada em “Ícone”"))
        sent = self.store.requests(other)
        self.assertEqual(
            [(item["pedido"], item["origem"]["id"]) for item in sent], [("", page), ("olha os botões", page)]
        )

    PASSING = """<style>body{margin:0}button{display:block;width:200px;height:40px;margin:0}</style><button>A</button><button>B</button>
      <button>C</button><button>D</button><script>addEventListener('message', ({data}) => {
      const passa = y => document.elementFromPoint(50, y).dispatchEvent(new PointerEvent('pointermove', {bubbles: true, clientX: 50, clientY: y}));
      const aceso = () => [...document.documentElement.children].filter(e => e.localName === 'div').length;
      if (data.teste === 'corre') { let n = 0, visto = 0; const anda = () => { visto += aceso(); passa(20 + 40 * (n++ % 4));
        if (n < 12) setTimeout(anda, 30); else parent.postMessage({retrato: [visto]}, '*'); }; anda(); }
      if (data.teste === 'engasga') { passa(20); setTimeout(() => {
        const fim = performance.now() + 120; while (performance.now() < fim); passa(60);
        setTimeout(() => parent.postMessage({retrato: [aceso()]}, '*')); }, 50); }
      if (data.teste === 'pousa') { passa(60); setTimeout(() => parent.postMessage({retrato: [aceso()]}, '*'), 200); } });</script>"""

    def test_outline_waits_for_the_pointer_to_rest(self):
        page = self.publish("Botões", self.PASSING)
        self.open(page)
        self.showing(page, 1)
        self.listen()
        self.click("#ask")
        self.pause(60)
        self.assertEqual(self.page_does("corre"), [0], "passar por cima não pode acender")
        self.assertEqual(self.page_does("pousa"), [1])

    def test_outline_never_lights_where_the_pointer_no_longer_is(self):
        """Um engasgo da máquina faz a espera vencer com um movimento ainda na fila."""
        page = self.publish("Botões", self.PASSING)
        self.open(page)
        self.showing(page, 1)
        self.listen()
        self.click("#ask")
        self.pause(60)
        self.assertEqual(self.page_does("engasga"), [0])
        self.assertEqual(self.page_does("pousa"), [1])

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
