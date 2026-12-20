---
name: fabrica-software
description: Use quando pedirem uma entrega completa ou a retomada de uma demanda da fábrica do SDLC. Não use para pedidos limitados a plano ou consulta.
---

# Entregar pela fábrica

Se a demanda tiver uma dificuldade específica, consulte as [sugestões do pstack](../../../fabrica/README.md#sugestões-do-pstack). Sugira apenas o que ajudar na etapa atual e indique a evidência esperada. A ausência do pacote não impede o fluxo nem muda os critérios de aceite.

1. Para iniciar, siga o [guia de operação](../../../fabrica/README.md#operação). Para retomar, rode `python -B -X utf8 fabrica/fluxo.py orientar <id> --json` na raiz do SDLC. Preserve evidências válidas.
2. Resolva o que falta conforme o projeto e o risco. Se apenas o recibo de `AC-2` sumiu, repita esse critério e atualize as políticas antes de revisar. Consulte as skills específicas conforme necessário.
3. Para uma entrega completa, siga o [guia de contribuição](../../../CONTRIBUTING.md). Atualize a documentação, registre o commit e conecte cada critério à prova. Quando o destino for o repositório remoto, acompanhe o PR com quadrinhos do TraceToon, o CI, o merge autorizado e a confirmação no destino. Registre pendências em issues sem duplicá-las.
4. Respeite o escopo pedido. Publicação externa exige autorização prévia. Informe como usar o resultado, a prova no destino, `pr-review.md` e pendências reais.
