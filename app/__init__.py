"""Miolo do Slate. Cada módulo só conhece os de cima desta lista:

errors, assets      o que todos usam
pages               lê e confere HTML, sem tocar no acervo
disk                grava com segurança
shelf               páginas e versões no disco
requests, notes,
presence            o que fica pendurado numa página
publishing          publicar, restaurar, opções, trocar texto
store               fachada: é o que servidor, janela e comandos enxergam
report, exporting,
desktop, session    tarefas pontuais sobre a fachada
server, window, cli as três portas de entrada
"""
