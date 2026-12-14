---
name: fabrica-verificar
description: Use quando for testar critérios e políticas para aprovar ou bloquear um candidato da fábrica do SDLC. Não use para implementar ou publicar.
---

# Revisar o candidato

Se o candidato acionar [provas ou fuzzing da fábrica](../../../fabrica/verificacao/README.md#uso-no-aceite), confira o ambiente local antes dos testes. Para prepará-lo, use `python -B -X utf8 fabrica/verificacao/preparar.py` com Python 3.11+.

1. Para um critério comum pendente, rode `python -B -X utf8 fabrica/fluxo.py checar <id> [--timeout segundos] <AC-N> -- <comando...>`. Exija que o teste detecte um resultado errado. Só vale o último recibo por critério do candidato atual.
2. Para cada crítico pendente, inclua verificador e entradas no candidato e use `checar <id> --contraprova "<diagnóstico esperado>" <AC-N> -- <comando...>`. Confira no recibo se o mesmo teste passa no original e rejeita a cópia defeituosa pela causa prevista. Se o total foi adulterado, espere código 1 e `Total inconsistente` na última linha de stderr. [Protocolo e exemplo](../../../fabrica/README.md#contraprova-de-um-critério-crítico).
3. Após os testes, gere `visao-pr <id>` e rode `verificar-politicas <id>`. Cada novo `checar` invalida a rodada. [Trate a causa](../../../fabrica/README.md#verificação) antes de repetir.
4. Registre `revisar <id> --decisao <aprovar|bloquear> --evidencias "<prova ou impedimento>"` e refaça `visao-pr <id>` para incluir a decisão e as políticas.
