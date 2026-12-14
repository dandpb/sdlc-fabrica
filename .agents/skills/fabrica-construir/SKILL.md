---
name: fabrica-construir
description: Use quando precisar implementar ou corrigir o candidato de uma demanda planejada na fábrica do SDLC. Não use para mudar o contrato ou aprovar a entrega.
---

# Construir o candidato

1. Implemente `spec.md` na entrada real do alvo, seguindo a intenção, o plano e as convenções do projeto. Se o contrato mudar, volte a `planejar`. Registre com `decidir` escolhas relevantes para revisão ou manutenção.
2. Na raiz do SDLC, fixe a versão com `python -B -X utf8 fabrica/fluxo.py candidatar <id> <arquivos...>`. Inclua produto, testes, entradas e configuração alterados, com caminhos relativos ao alvo.

Por exemplo, `candidatar datas datas.py test_datas.py` fixa código e teste para novas provas. Rode as [políticas](../../../fabrica/README.md#verificação) depois dos comandos de aceite.
