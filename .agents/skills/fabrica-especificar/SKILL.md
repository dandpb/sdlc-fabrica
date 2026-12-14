---
name: fabrica-especificar
description: Use quando for abrir ou replanejar uma demanda da fábrica do SDLC com critérios verificáveis. Não use para implementar ou consultar a fase.
---

# Definir o resultado

1. Para demanda nova, rode `python -B -X utf8 fabrica/fluxo.py iniciar <id> --alvo <alvo> --pedido "<pedido>"`.
2. Em `fabrica/execucoes/<id>/`, delimite público, motivo e escopo em `intent.md`. Escreva um resultado observável por linha em `spec.md`, como `- [AC-1] Rejeita datas inválidas.` Liste próximos passos e provas em `plan.md`.
3. Para regras críticas, marque `- [AC-2] [crítico] A soma confere com o total.` O marcador exige [contraprova](../../../fabrica/README.md#contraprova-de-um-critério-crítico). Descreva em `plan.md` o erro a induzir e o diagnóstico esperado, por exemplo, aumentar o total em 1 deve produzir `Total inconsistente`.
4. Ao criar ou alterar esses arquivos, rode `planejar <id> --risco <baixo|moderado|alto>`. Em risco alto, registre a [decisão humana](../../../fabrica/README.md#risco-e-autorização) com `--decisao`.
