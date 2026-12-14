# SDLC Fábrica

Modelo de fábrica de software com CLI em Python, políticas versionadas e evidências de aceite. Cada demanda registra uma intenção, os arquivos da entrega, critérios verificáveis e uma revisão. O fluxo protege os recibos e o conteúdo avaliado com SHA-256.

## Começar um projeto

1. Escolha **Use this template** no GitHub e crie um repositório para o projeto. Clone a cópia e abra a raiz.
2. Use Python 3.12 e Node.js 24. Em um checkout novo, prepare as ferramentas e execute a mesma verificação do CI.

```sh
python -B -X utf8 fabrica/verificacao/preparar.py
python -B -X utf8 ci/preparar.py
python -B -X utf8 ci/catalogo.py
```

A preparação usa ambientes Python locais e `npm ci` no gerenciador. Em Linux, o Chromium precisa das bibliotecas do sistema exigidas pelo Playwright. Os testes usam dados descartáveis. A CLI de verificação chega até a prontidão local. Nenhum desses comandos publica versões.

3. Abra a [primeira demanda](fabrica/README.md#operação) ou use as [skills da fábrica](.agents/skills/). Os arquivos em `fabrica/execucoes/` pertencem a cada ambiente. O único estado distribuído é um exemplo sintético de compatibilidade.
4. Adapte os caminhos, comandos e limites do [catálogo](fabrica/politicas.json) ao produto. Ao substituir um exemplo, atualize também seus testes, preparo e campanhas. Rode `python -B -X utf8 -m unittest discover -s fabrica`.

## O que vem no template

| Área | Onde consultar |
|---|---|
| Planejamento, aprovação, dispensa, recuperação e entrega | [Operação da CLI](fabrica/README.md) |
| Modelo TLA+, provas Z3 e fuzzing diferencial | [Verificação](fabrica/verificacao/README.md) |
| Oito cenários reproduzíveis da CLI | [Avaliação](fabrica/avaliacao/README.md) |
| Eve, quatro especialistas e consulta à CLI | [Agentes da fábrica](eve/README.md) |
| Busca e exemplo de indexação no OpenRAG | [Configurar a base documental](eve/README.md#conectar-o-openrag) |
| Evals dos agentes e contraprova em Windows e Linux | [Executar os evals](eve/README.md#avaliações-dos-agentes) |
| Exemplo Python com invariantes e teste de mutação | [Simulador](simulador-tsunami/README.md) |
| Exemplo TypeScript com SQLite, análise de exportações e navegador | [Gerenciador de skills](gerenciador-skills/README.md) |
| Execução em Linux e Windows | [Workflow da fábrica](.github/workflows/fabrica.yml) |

O catálogo inicial contém 13 regras obrigatórias e seis em observação. Uma falha em `shadow` gera aviso. Consulte os recibos para distinguir aprovação, aviso, dispensa e regra fora de escopo. O workflow usa permissões de leitura e conserva os recibos por 14 dias. Revise as evidências geradas antes de colocar dados privados em um projeto público.

## Avaliar uma promoção

Em **Actions**, execute manualmente [Estabilidade das seis políticas](.github/workflows/estabilidade.yml). Cada sistema recebe dois ambientes novos. Para repetir uma rodada em uma cópia local com Git, rode `python -B -X utf8 ci/estabilidade.py` na raiz. O script prepara os exemplos em pasta descartável e simula as seis políticas como obrigatórias em memória.

Leia `recibos/estabilidade.json` no artefato de cada job. Confira o commit, o hash do catálogo, as medições do caso original e o diagnóstico das contraprovas. Uma divergência em controle obrigatório falha o job. Os controles com `exploratorio: true` registram limites de cobertura para a decisão de promoção. Verifique especialmente os registros com `confirmado: false`, mesmo quando o job passou.
