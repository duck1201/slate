# Arquitetura

Regra geral: cada peça conhece só as de baixo. O que é de fora (GTK, WebKit, avisos do sistema, página
publicada) fica atrás de um adaptador, e só ele sabe as manhas.

## Pastas

| Pasta | O que tem |
| --- | --- |
| `slate.py` | Porta de entrada do terminal e dos testes |
| `app/` | O miolo, em Python |
| `app/window/` | A janela GTK |
| `web/js/` | A interface, em módulos |
| `web/css/` | O estilo, um arquivo por parte da tela |
| `web/ponte/` | Os módulos que entram em cada página servida à janela |
| `icones/` | O ícone do programa |
| `skill/` | O que ensina o Claude Code a usar o Slate |
| `tests/` | Acervo e servidor, interface no WebKit, janela de verdade |

## Miolo

`disk` grava com segurança. `shelf` guarda páginas e versões. `requests`, `notes` e `presence` cuidam do que fica
pendurado numa página. `questions` guarda a pergunta da
sessão. `covers` faz as capas da lista e as miniaturas das opções, num processo à parte. `publishing` cria versões. `store` é a fachada que servidor, janela e comandos enxergam.

- **Comando novo:** uma função com `@command` em `cli.py`.
- **Ação nova da janela:** um método em `server.Actions`.
- **Formato novo de arquivo:** uma classe em `exporting.EXPORTERS`.
- **Jeito novo de achar um elemento no código:** uma função em `report.FINDERS`.

## Interface

`state.js` guarda o que está aberto. Quem desenha algo se inscreve com `onRender`; quem muda algo chama
`render()`, sem saber quem vai redesenhar. `frames.js` é o único que fala com as páginas: os outros registram
`onMessage`. `host.js` tem dois adaptadores com os mesmos métodos, a janela GTK e o navegador.
`porta.js` lista tudo que a janela e os testes podem chamar por fora.

## Segurança

- A página roda isolada (`sandbox` sem `allow-same-origin`): sem internet, sem a API, sem ver outras páginas.
- Ações exigem o cabeçalho `X-Slate`, que outra origem não consegue mandar, e o endereço certo em `Host`.
- O pedido é escrito e enviado pela janela. Uma página não consegue pedir nada sozinha.
- O que vem da página chega à sessão marcado como dado, não como instrução.

## Decisões que custaram caro

- **Rolagem:** quadro que nasce com `pointer-events: none` ou `inert` nunca mais rola no WebKit. Por isso uma opção só
  carrega quando é vista (`options.bring`).
- **Troca de tela:** a nova aparece por cima e a antiga só sai no fim (`frames.appear`). Apagar as duas ao mesmo tempo
  deixa o fundo à mostra e parece piscar.
- **Nunca cancelar um carregamento:** quem sai de cena passa por `frames.retire`, que espera ele terminar. Cancelar no
  meio derruba o processo de rede do WebKit: é a CVE-2025-12105 da libsoup, sem correção no Debian 13 (3.6.5-3). Antes
  disso, trocar de página depressa derrubava umas seis vezes por minuto.
- **Páginas vivas pesam:** na tela, só a que a pessoa vê e as opções que ela já abriu. Miniatura e capa são imagens.
- **Coleta de lixo:** só na thread principal (`toolkit.collect_on_main_loop`). Numa thread do servidor ela pode
  destruir um objeto do WebKit e abortar o programa.
- **60 quadros:** o WebKit limita a página; `toolkit.unlock_frame_rate` solta.
- **`TCP_NODELAY`:** sem ele cada resposta espera cerca de 40 ms.
- **Mouse a 8000 Hz:** Python só ouve movimento durante um clique na barra.
- **`fsync` antes de trocar arquivo:** queda de energia deixava página vazia.
- **PDF:** o WebKit imprime cada pixel com 0,8 ponto, e a impressora em arquivo do GTK só atende em inglês.
- **Parte com `inert`** some do teste de clique: `places.switchedOff` procura pela posição.
- **Botão desativado** não recebe clique: a escolha de elemento usa eventos de ponteiro.

## Conferir à mão

O teste da janela cobre a roda do mouse. Ao mexer em `app/window`, confira também: arrastar pela barra, dois
cliques para maximizar, redimensionar, F11 e Esc, desenhar e ver o traço na foto, aviso do sistema e o clique
nele, reabrir pelo aviso de atualização, link externo e download.
Ao mexer na animação do menu lateral, olhe numa tela acima de 60 Hz: a sessão de teste só desenha a 60.

