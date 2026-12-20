# SDLC Fábrica

Modelo de fábrica de software com CLI em Python, políticas versionadas e evidências de aceite. Cada demanda registra uma intenção, os arquivos da entrega, critérios verificáveis e uma revisão. O fluxo protege os recibos e o conteúdo avaliado com SHA-256.

## Primeira vez aqui?

Na raiz de uma cópia do repositório, com Python 3.12, rode o exercício guiado. Ele usa apenas a biblioteca padrão e uma pasta temporária. Nenhuma chave ou conta é necessária.

```sh
python -B -X utf8 ci/primeiro_ciclo.py --interativo
```

Você vai validar uma data, ver uma entrega ser recusada após uma edição e conferir o programa no destino. Quando aparecer **Ciclo fechado**, a prática terminou. Use o [guia de entrada](docs/primeiros-passos.md) para guardar os recibos e repetir o percurso manualmente.

| Quero | Por onde seguir |
| --- | --- |
| Experimentar sem instalar pacotes | [Primeiro ciclo e provas](docs/primeiros-passos.md#1-pratique-sem-rede) |
| Entender um projeto que já existe | [Retomar uma demanda](docs/primeiros-passos.md#2-retome-uma-demanda) |
| Repetir a bateria da fábrica | [Preparo, execução e diagnóstico](docs/primeiros-passos.md#3-prepare-a-bateria-completa) |
| Adotar a fábrica em outro projeto | [Primeira mudança](docs/primeiros-passos.md#5-aplique-no-seu-projeto) |
| Trabalhar com um agente | [Sugestões do pstack](fabrica/README.md#sugestões-do-pstack) e [skills da fábrica](.agents/skills/) |

## Contribuir e publicar

Siga o [guia de entrega](CONTRIBUTING.md) para ligar cada critério à sua prova, atualizar a documentação, publicar o commit e conferir os quadrinhos e o CI do PR. Após a integração, confirme a versão no destino e registre pendências em issues.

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

Leia `recibos/estabilidade.json` no artefato de cada job. Confira o commit, o hash do catálogo, as medições do caso original e o diagnóstico das contraprovas. As 22 medições são obrigatórias. Incluem a suíte de exportações vazia, exportação órfã com importação dinâmica, catálogo e Vila sem asserções e persistência sem verificações. Uma falha de preparação não vale como detecção do defeito. Em uma máquina preparada, use `python -B -X utf8 ci/estabilidade.py --local` para copiar os ambientes locais sem reinstalar dependências. Antes de promover uma regra, valide as duas rodadas nos dois sistemas.
