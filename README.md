# SDLC Fábrica

Modelo de fábrica de software com CLI em Python, políticas versionadas e evidências de aceite. Cada demanda registra uma intenção, os arquivos da entrega, critérios verificáveis e uma revisão. O fluxo protege os recibos e o conteúdo avaliado com SHA-256.

## Começar um projeto

1. Escolha **Use this template** no GitHub e crie um repositório para o projeto. Clone a cópia e abra a raiz.
2. Use Python 3.12 e Node.js 24. Em um checkout novo, prepare as ferramentas e execute a mesma verificação do CI.

```sh
python -B -X utf8 fabrica/verificacao/preparar.py
python -B -X utf8 ci/preparar.py
python -B -X utf8 ci/catalogo.py
python -B -X utf8 ci/matriz.py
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

## Verificar os cenários da CLI

O CI de push na main, pull request e execução manual roda a matriz em Ubuntu e Windows em jobs independentes do catálogo. O resumo em `recibos/matriz-resumo.json` guarda hashes, duração, resultado e a categoria do erro por caso. O processo falha por cenário ausente ou repetido, erro do executor, falha de asserção, ciclo aberto ou hashes divergentes. O relatório bruto fica em diretório descartável. Os controles retiram um resultado e injetam falhas na saída de uma rodada real.

A execução principal imprime o SHA-256 do resumo salvo com `modo=principal`. Ao usar `checar` com contraprova, confira esse valor em `stdout_trecho` do recibo de checagem. A rodada de controle preserva o arquivo e as durações da execução principal.

## Avaliar uma promoção

Em **Actions**, execute manualmente [Estabilidade das seis políticas](.github/workflows/estabilidade.yml). Cada sistema recebe dois ambientes novos. Para repetir uma rodada em uma cópia local com Git, rode `python -B -X utf8 ci/estabilidade.py` na raiz. O script prepara os exemplos em pasta descartável e simula as seis políticas como obrigatórias em memória.

Leia `recibos/estabilidade.json` no artefato de cada job. Confira o commit, o hash do catálogo, as medições do caso original e o diagnóstico das contraprovas. As 21 medições são obrigatórias. Incluem os casos de exportação órfã com importação dinâmica, catálogo e Vila sem asserções, e persistência sem verificações. Uma falha de preparação não vale como detecção do defeito. Em uma máquina preparada, use `python -B -X utf8 ci/estabilidade.py --local` para copiar os ambientes locais sem reinstalar dependências. Antes de promover uma regra, valide as duas rodadas nos dois sistemas.
