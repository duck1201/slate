# Ideias para depois

Anotadas e analisadas em 25/12/2026. Decisão: usar o Slate como está e só fazer uma delas quando a falta aparecer.

## 1. Apontar no programa de verdade
Abrir um endereço local, como `localhost:3000`, dentro do Slate e usar o "Pedir mudança" no app real.
O pedido mexeria no código do projeto, não numa página publicada.
- **Fazer quando:** houver um app web em andamento. Programa nativo fica de fora. É a de mais valor.
- **Já provado:** a janela consegue injetar a ponte (`web/ponte`) num app de outra porta, por um `UserScript` do WebKit em
  todos os quadros, e ela responde. O filtro de endereço do próprio WebKit não funcionou com porta: compare
  `location.origin` no script.
- **Falta:** com `Content-Security-Policy` rígida o script roda, mas o `import()` dos módulos é barrado. O caminho é
  mandar a ponte num arquivo só. Ainda não testado.
- **Falta:** `report.FINDERS` só procura em HTML, JS, CSS e SVG; um projeto pede também `.tsx`, `.vue` e afins.

## 2. Página viva
Uma página que lê log, arquivo ou banco e se atualiza sozinha, sem gastar tokens.
- **Fazer quando:** existir algo que se abre todo dia só para conferir.
- Cada página declara os arquivos exatos que lê, e a pessoa aprova uma vez, na janela. Se a lista mudar, pede de novo.
- A página já não tem internet, mas um link externo poderia levar embora o que ela leu: nela, eles ficam bloqueados.

## 3. Página com botões de verdade
Botões que rodam comandos: testes, reiniciar um bot, gerar um build.
- **Provavelmente não fazer:** pedir ao Claude ou rodar no terminal já resolve, e é a de maior risco.
- Se fizer, depois da 2, porque a aprovação é a mesma peça: comando exato, aprovado uma vez, e de novo se mudar.
- O botão é desenhado pelo Slate, fora da página. Dentro dela, a própria página poderia clicar.

## 4. Apontar na foto de um programa nativo
A sessão manda uma foto da janela do programa, e a pessoa clica, risca e pede em cima dela, sem refazer a tela em HTML.
- **Fazer quando:** o Slate estiver sendo usado para mostrar tela de programa que já existe. É menor que a 1 e serve para
  qualquer programa.
- **Limite:** não acha o elemento no código. A sessão se guia pela foto e pelo que a pessoa escreveu.
