# Ideias para depois

Anotadas em 25/12/2026. São boas, mas não são para agora.

## 1. Apontar no programa de verdade
Abrir um endereço local, como `localhost:3000`, dentro do Slate e usar o "Pedir mudança" no app real.
O pedido mexeria no código do projeto, não numa página publicada.
- Só vale para programa com interface web.
- Falta provar que dá para injetar a ponte (`web/ponte`) num app que não foi servido pelo Slate.

## 2. Página viva
Uma página que lê log, arquivo ou banco e se atualiza sozinha, sem gastar tokens.
- Cada página declara os arquivos exatos que lê, e a pessoa aprova uma vez.
- Se a lista mudar, pede de novo.

## 3. Página com botões de verdade
Botões que rodam comandos: testes, reiniciar um bot, gerar um build.
- Mesma regra: comando exato, aprovado uma vez, e de novo se mudar.
- Fazer depois da 2, porque a aprovação é a mesma peça.
