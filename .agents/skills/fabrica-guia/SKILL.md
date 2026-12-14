---
name: fabrica-guia
description: Use quando perguntarem a fase, os impedimentos ou o próximo passo de uma demanda da fábrica do SDLC. Não use para alterar a execução.
---

# Consultar a demanda

1. Sem ID, compare pedido e alvo com `fabrica/execucoes/*/estado.json`. Se houver ambiguidade, liste IDs, alvos e fases e pare.
2. Na raiz do SDLC, consulte `python -B -X utf8 fabrica/fluxo.py orientar <id> --json`. Reserve `status <id> --json` para histórico.
3. Informe fase, último avanço, impedimentos, próxima ação e referência da entrega, se houver. Se `pronta_para_entrega=false` em `pronta`, indique o motivo do bloqueio.

A consulta é somente leitura. Se o pedido incluir avançar, siga a [operação](../../../fabrica/README.md#operação) desde o estado atual.
