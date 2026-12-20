---
name: fabrica-entregar
description: Use quando for disponibilizar e acompanhar uma entrega aprovada pela fábrica do SDLC. Não use para aprovar candidatos ou publicar sem autorização.
---

# Entregar e acompanhar

Para entregas no repositório, siga o [guia de entrega](../../../CONTRIBUTING.md). Confira o commit, a documentação e as evidências de cada critério. No PR, valide uma única imagem do TraceToon e a transcrição renderizada. Confira o CI e as revisões na versão atual antes do merge autorizado. Verifique a branch de destino e registre em issues o trabalho que restar. Se faltar autorização, informe a ação pendente.

1. Planeje o retorno conforme o risco. Antes de publicar externamente, confirme a [autorização](../../../fabrica/README.md#risco-e-autorização) e rode `python -B -X utf8 fabrica/fluxo.py prontidao <id>`. Se houver bloqueio, pare.
2. Disponibilize e teste no destino. Se falhar, preserve a prova e aplique o retorno cabível. Após sucesso, `entregar <id> --referencia "<acesso>" --prova "<resultado>"` confere a integridade e registra a entrega. Uma prova local seria “A CLI recusou 30/02 e aceitou 28/02”. Para publicação, acrescente `--ambiente externo --autorizacao "<referência>"`.
3. Registre `fechar <id> --sinal "<sinal>" [--retorno "<acompanhamento>"]`. Informe acesso e pendências.
