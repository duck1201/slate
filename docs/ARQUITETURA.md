# Arquitetura

Regra geral: cada peça conhece só as de baixo. O que é de fora (GTK, WebKit, avisos do sistema, página
publicada) fica atrás de um adaptador, e só ele sabe as manhas.

## Pastas

| Pasta         | O que tem                                                                                               |
| ------------- | ------------------------------------------------------------------------------------------------------- |
| `src/`        | O programa, em Rust                                                                                     |
| `src/window/` | A janela. `linux.rs` guarda as manhas do GTK e do WebKit; `other.rs`, o mínimo para Windows e Mac       |
| `textos/`     | Um arquivo por idioma                                                                                   |
| `web/js/`     | A interface, em módulos                                                                                 |
| `web/css/`    | O estilo, um arquivo por parte da tela                                                                  |
| `web/ponte/`  | Os módulos que entram em cada página servida à janela                                                   |
| `icones/`     | O ícone do programa                                                                                     |
| `skill/`      | O que ensina o Claude Code a usar o Slate                                                               |
| `pacotes/`    | O que monta os pacotes: `linux.sh` faz todos os de Linux, `windows.iss`, o instalador do Windows, e `imagens.py`, o ícone e as imagens dele |
| `tests/`      | Comandos e servidor, interface no WebKit, janela de verdade. `slate.py` é o programa visto pelos testes |

## Miolo

`disk` grava com segurança. `shelf` guarda páginas e versões. `requests`, `notes` e `presence` cuidam do que fica
pendurado numa página. `questions` guarda a pergunta da
sessão. `covers` faz as capas da lista e as miniaturas das opções, num processo à parte. `screens` passa pelos menus da página e desenha cada tela; `book` junta as imagens num PDF e `bundle` faz o HTML de um arquivo só. `publishing` cria versões. `store` é a fachada que servidor, janela e comandos enxergam.

- **Comando novo:** uma linha em `cli::parser` e um caso em `cli::run`.
- **Ação nova da janela:** um caso em `server::Inside::act`.
- **Jeito novo de achar um elemento no código:** uma função em `report::FINDERS`.
- **Texto novo:** no programa, um nome em `textos/*.json` e `tr!("nome")`. Na tela, `t('Texto em português')` no
  JavaScript ou `{{Texto}}` no HTML, e a tradução em `textos/en.json`. Um teste acusa o que faltar ou sobrar.

O executável leva dentro a interface, a fonte, os textos e a skill.

## Interface

`state.js` guarda o que está aberto. Quem desenha algo se inscreve com `onRender`; quem muda algo chama
`render()`, sem saber quem vai redesenhar. `frames.js` é o único que fala com as páginas: os outros registram
`onMessage`. `host.js` tem dois adaptadores com os mesmos métodos, a janela do Slate e o navegador.
`porta.js` lista tudo que a janela e os testes podem chamar por fora.

## Segurança

- A página roda isolada (`sandbox` sem `allow-same-origin`): sem internet, sem a API, sem ver outras páginas.
- Fora da tela, quem desenha capa, PDF e imagem barra a navegação (`linux::stay_home`): a regra de conteúdo cobre o que a página
  carrega, não para onde ela vai, e ela saía para a internet sozinha.
- Ações exigem o cabeçalho `X-Slate`, que outra origem não consegue mandar, e o endereço certo em `Host`.
- Apagar de vez só existe na janela, com confirmação, e só para o que já está na lixeira. Nenhum comando faz isso.
- O pedido é escrito e enviado pela janela. Uma página não consegue pedir nada sozinha.
- O que vem da página chega à sessão marcado como dado, não como instrução.
- A interface fala com a janela por `/api/janela`, com uma chave sorteada a cada abertura. Um navegador comum que abra o mesmo
  endereço não a recebe, e as páginas também não. A segunda chamada do programa lê a chave em `.janela.porta`.

## Decisões que custaram caro

- **Rolagem:** quadro que nasce com `pointer-events: none` ou `inert` nunca mais rola no WebKit. Por isso uma opção só
  carrega quando é vista (`options.bring`).
- **Troca de tela:** a nova aparece por cima e a antiga só sai no fim (`frames.appear`). Apagar as duas ao mesmo tempo
  deixa o fundo à mostra e parece piscar.
- **Fonte no `<head>`:** no fim do arquivo ela cairia dentro do `<body>`, e a página que se refaz a cada clique a apagaria: o
  texto trocava de fonte e os botões encolhiam. `markup::into_head` põe no lugar, na janela e no HTML salvo.
- **Nunca cancelar um carregamento:** quem sai de cena passa por `frames.retire`, que espera ele terminar. Cancelar no
  meio derruba o processo de rede do WebKit: é a CVE-2025-12105 da libsoup, sem correção no Debian 13 (3.6.5-3). Antes
  disso, trocar de página depressa derrubava umas seis vezes por minuto.
- **Páginas vivas pesam:** na tela, só a que a pessoa vê e as opções que ela já abriu. Miniatura e capa são imagens.
- **Volta instantânea:** as três últimas páginas ficam prontas, paradas e com `opacity: 0` por baixo (`frames.putAway`), e voltam
  como foram deixadas. Paradas, não gastam processador. Com `visibility: hidden` elas voltariam sem rolar com a roda do mouse.
  Versão nova, página apagada e Recarregar jogam a guardada fora.
- **60 quadros:** o WebKit limita a página; `linux::unlock_frame_rate` solta.
- **30 quadros até o primeiro clique:** o WebKit segura quadro de outra origem, e toda página nossa é isolada. A interface não tem
  esse limite, então ela marca o passo por mensagem até a pessoa clicar (`web/ponte/pace.js`). Não troque por
  `allow-same-origin`, que abriria a página para o resto.
- **Passo da roda:** o WebKit usa a altura da janela elevada a 2/3 (87 px na janela padrão, 97 maximizada), e o Chromium, 120.
  A rolagem parecia lenta sem perder quadro nenhum. `linux::walk_like_a_browser` iguala; o touchpad não muda.
- **Lentidão, o que já foi medido** (26/12/2026, `tests/medir.py`, a 60 Hz). A placa de vídeo já é usada: não há o que ligar.
  Não compensaram: anunciar ou guardar os módulos da ponte (a cascata inteira leva uns 6 ms), tirar o canto arredondado do palco,
  parar as opções escondidas e guardar em memória o resumo das páginas (3 ms com 10, 34 ms com 300). Compensou não refazer a
  lista a cada escolha: de 23 para 2 ms com 80 linhas. O gasto de processador oscila muito entre rodadas: alterne antes e depois.
- **`TCP_NODELAY`:** sem ele cada resposta espera cerca de 40 ms.
- **Tamanho da janela:** o tao conta a sombra; guardar esse número fazia a janela crescer a cada abertura.
- **Acento enquanto se digita:** o wry desliga a prévia; `linux::attach` liga de novo.
- **tao e wry, sem Tauri:** o Slate já tem servidor próprio. O resto do Tauri seria peso e mais uma porta para as páginas.
- **`fsync` antes de trocar arquivo:** queda de energia deixava página vazia.
- **Mandar para outra sessão:** vai o caminho da página, a foto da tela que a pessoa via e o aviso de não ler tudo; nunca
  o conteúdo. Medido em 26/12/2026 com uma página de 147 KB, 3 rodadas de cada lado, no Sonnet 5.6: o material lido caiu
  de 39 para 25 mil tokens, com os mesmos 10 acertos em 10. Ao mexer em `report.rs` ou na skill para gastar menos, repita
  a comparação.
- **Quando a skill abre uma página:** só se a pessoa pedir ou houver algo a decidir olhando, e só o pedaço em questão.
  Medido em 26/12/2026. Gatilho, com 14 mensagens de fronteira e 3 rodadas no Sonnet 5.6: a descrição nova acertou todas; a
  antiga abria página para "monta um painel com o uso de disco". Uma tela de um produto, com 2 rodadas no Opus 5.6: de 17,0
  para 13,3 mil tokens de saída, sem perder nada do que foi pedido. Em páginas pequenas não economiza. Um limite em KB foi
  testado e saiu: não economizava e fazia sumir dado que a pessoa tinha dado.
- **PDF leve:** sombra borrada vira uma imagem transparente do tamanho da folha, e o navegador trava a cada zoom. Com
  várias telas, cada folha é uma imagem no dobro do tamanho; com uma só, é o PDF do WebKit sem as sombras, e o texto
  continua sendo texto.
- **Telas guardadas:** a volta pelos menus fica em `.telas` enquanto o programa está aberto (`screens::Shelved`): só as quatro
  últimas páginas, até 60 MB, uma volta por vez. Versão nova, página apagada ou programa fechado jogam fora. O retrato da
  tela aberta nunca é guardado.
- **Marca de foco:** o WebKit marca também o que o programa focou depois de um clique. Só vale com `.keys`, que o Tab e as
  setas ligam e o mouse desliga.
- **Achar as telas:** `web/ponte/screens.js` reconhece menus pela marcação, pelo nome da classe ou por ter só um item
  aceso. O que ele não acha a pessoa acrescenta, navegando até lá.
- **Tela muito alta:** acima do que o cairo desenha no dobro do tamanho, ela sai no tamanho normal, e a janela de desenho encolhe junto
  (`linux::zoom_to`). Mudar só o zoom dobrava a largura que a página via, nela e em todas as seguintes.
- **Volta que falha:** a pasta das telas fica, com o erro em `fim.json`. Sem ela, a caixa de salvar esperava para sempre.
- **Memória que demora:** a página aparece em 400 ms, mas só escreve depois de saber o que estava guardado. Antes, uma resposta
  lenta fazia a página gravar por cima.
- **Número de pedido não se repete:** o descartado de número mais alto fica no arquivo, porque a sessão pode tê-lo lido.
- **AppImage:** o WebKit procura os processos dele num caminho fixo. `pacotes/linux.sh` troca esse caminho por um relativo do mesmo
  tamanho, e `pacotes/AppRun` roda de dentro da imagem só os comandos que usam o WebKit: os outros recebem caminhos da pessoa.
- **Retrato:** a tela aberta vai para o arquivo como está porque a página manda o próprio HTML daquele instante, sem os
  scripts, e ele é desenhado de novo fora da janela.
- **Imagem que não veio:** toda imagem que o programa desenha passa por `dom.picture`, que tenta de novo. O WebKit guarda
  a falha, e o ícone quebrado ficaria lá.
- **PDF:** o WebKit imprime cada pixel com 0,8 ponto, e a impressora em arquivo do GTK só atende em inglês.
- **Aberta já maximizada**, a janela restaurada cai com o canto no meio da tela. É o GNOME que escolhe o lugar, igual para
  toda janela GTK, e no Wayland o programa não opina.
- **Gesto da pessoa:** o WebKit conta como gesto até a chamada que a janela faz na interface, e vale por uns 5 s em qualquer
  lugar. `web/js/gesture.js` separa o que foi na página.
- **Parte com `inert`** some do teste de clique: `places.switchedOff` procura pela posição.
- **Botão desativado** não recebe clique: a escolha de elemento usa eventos de ponteiro.

## Conferir à mão

O teste da janela cobre rolagem, desenho, teclado, arrastar pela barra, maximizar, tela cheia, janela única e fechar. Ao mexer
em `src/window`, confira também: redimensionar pela borda, acento enquanto digita, aviso do sistema e o clique nele, reabrir
pelo aviso de atualização, link externo e download.
Ao mexer em animação ou na troca de página, olhe numa tela acima de 60 Hz: a sessão de teste só desenha a 60. Para comparar tempo,
quadros e gasto antes e depois, `python3 tests/medir.py`, com `SLATE_PROGRAMA` apontando o programa antigo.
Windows e Mac: em 26/12/2026 a janela abriu e mostrou uma página nas máquinas do GitHub, e os instaladores funcionaram. Ninguém usou
no dia a dia. O `.github/workflows/build.yml` monta os dois, tira uma foto da tela, e só roda à mão. No Windows, `slate wait` ainda não percebe
quando a sessão que o chamou morre, e a página fica marcada como atendida até ele ser encerrado.
Som: uma página com áudio tocando se cala ao sair da tela e continua na volta. O teste não tem saída de som.
Sair da página enquanto a foto do pedido é feita: o rascunho guarda a sessão escolhida. O teste não tem foto que demore.
Capa e foto de uma página muito lenta: o prazo de 700 ms conta de quando chega a vez dela; só dá para ver numa máquina carregada.
