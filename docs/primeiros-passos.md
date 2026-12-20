# Da primeira execução à primeira entrega

Comece na pasta que contém `fabrica/`, `ci/` e `eve/`. Para contribuir, clone o repositório com Git e trabalhe em uma branch. Para uma experiência descartável basta uma cópia dos arquivos. Os comandos abaixo funcionam no PowerShell e em um terminal Linux. Use o executável de Python 3.12 disponível no seu terminal, inclusive no comando depois de `--`.

| Se você tem | Faça | Como saber que deu certo |
| --- | --- | --- |
| Só Python | [Prática](#1-pratique-sem-rede) | O programa aceita 29/02/2024, recusa 30/02/2024 e fecha o ciclo |
| Uma demanda em andamento | [Consulta](#2-retome-uma-demanda) | Você encontra a fase, o motivo e o próximo passo |
| Git, Python, Node e acesso à rede para instalar | [Bateria completa](#3-prepare-a-bateria-completa) | Você identifica a etapa com falha ou a lacuna de cobertura |
| Uma tarefa real | [Roteiro manual](#4-faça-o-ciclo-manual) e [adoção](#5-aplique-no-seu-projeto) | A revisão e a prova correspondem à versão entregue |

## 1. Pratique sem rede

Escolha uma pasta **nova**. O exemplo abaixo guarda tudo em `recibos/aula`, que o Git ignora. Se ela já existe, escolha outro nome em todos os comandos. Sem `--destino`, a pasta é temporária e desaparece ao sair. Sem `--interativo`, as cinco etapas rodam sem pausas.

```sh
python -B -X utf8 ci/primeiro_ciclo.py --destino recibos/aula --interativo
```

A cada pausa, tente prever o resultado antes de pressionar Enter.

| Etapa | O que observar |
| --- | --- |
| 1. Especificar | A intenção explica o objetivo. A especificação dá exemplos e o plano indica as ações. O critério `AC-1` pode ser refutado com uma data. |
| 2. Construir e verificar | O candidato reúne o [programa](../exemplos/datas/datas.py) e os [testes](../exemplos/datas/test_datas.py). Os recibos ligam o teste àqueles arquivos. |
| 3. Revisar | A prévia entra na validação das políticas. A revisão simulada do exemplo deixa o candidato em `pronta`. Ainda falta experimentar no destino. |
| 4. Experimentar | A prática altera uma cópia de `datas.py`. Mesmo com aprovação anterior, tanto a consulta quanto a entrega devem recusar a mudança. A prática restaura exatamente os bytes aprovados. |
| 5. Entregar e fechar | O terminal confere dois resultados no destino local. Só então a CLI registra a entrega e o sinal de fechamento. |

Confira o resultado por conta própria. O terceiro comando deve imprimir **Data inválida** e retornar código 1. Execute os comandos individualmente se o seu terminal parar no primeiro erro.

```sh
python -B -X utf8 fabrica/fluxo.py --raiz recibos/aula orientar datas --json
python -B -X utf8 recibos/aula/projeto/datas.py 29/02/2024
python -B -X utf8 recibos/aula/projeto/datas.py 30/02/2024
```

Abra `recibos/aula/fabrica/execucoes/datas/pr-review.md` e encontre o AC-1. Na mesma pasta, compare `spec.md`, `estado.json` e os arquivos de `evidencias/`. Se a fase for `fechada`, o campo `pronta_para_entrega` deve ser falso. Esta demanda já terminou.

## 2. Retome uma demanda

Uma cópia nova traz o exemplo sintético `piloto-guia`. As execuções reais ficam no ambiente que as criou. Use o identificador da sua execução no lugar de `piloto-guia`.

```sh
python -B -X utf8 fabrica/fluxo.py orientar piloto-guia --json
python -B -X utf8 fabrica/fluxo.py orientar piloto-guia --situacao bug --json
python -B -X utf8 fabrica/fluxo.py status piloto-guia --json
```

Leia `fase`, `impedimentos` e `proximo_passo`. A segunda consulta sugere uma técnica do [pstack](../fabrica/README.md#sugestões-do-pstack) e uma alternativa local. A terceira mostra o histórico. Para a prática anterior, inclua `--raiz recibos/aula` antes da ação e use o ID `datas`.

| Fase | Próxima decisão |
| --- | --- |
| `triagem` | Preencha intenção, especificação e plano. Classifique o risco. |
| `construcao` | Implemente, selecione os arquivos materiais e registre o candidato. |
| `verificacao` | Examine os recibos e resolva os impedimentos. Ao trocar um arquivo, registre outro candidato e repita as verificações. |
| `pronta` | Consulte a prontidão novamente e teste no destino autorizado. |
| `entregue` | Registre o sinal observado e como acompanhar o retorno. |
| `fechada` | Consulte o histórico. Uma nova mudança precisa de outra demanda. |

## 3. Prepare a bateria completa

Para reproduzir a configuração do CI, use Git, Python 3.12 com `venv`, Node.js 24 e npm. Em Linux, instale também as bibliotecas de sistema do Chromium exigidas pelo Playwright. Comece com um diagnóstico. O código 2 indica que ainda faltam ferramentas ou arquivos.

```sh
git status --short
python --version
node --version
npm --version
python -B -X utf8 ci/rodada.py --diagnostico
```

Em uma cópia nova com acesso aos registros de pacotes e aos binários de TLC e Chromium, execute o preparo uma vez. Os comandos de instalação recriam dependências locais. O primeiro prepara TLC, Java, Z3 e Hypothesis. O segundo instala o simulador, o gerenciador e o navegador. O terceiro instala o Eve.

```sh
python -B -X utf8 fabrica/verificacao/preparar.py
python -B -X utf8 ci/preparar.py
npm --prefix eve ci --no-fund --no-audit
python -B -X utf8 ci/rodada.py --diagnostico
```

O diagnóstico confere a presença dos arquivos básicos. A execução abaixo exercita as ferramentas. O catálogo e a estabilidade leem a lista de arquivos do Git. Confira `git status` e inclua intencionalmente arquivos novos com `git add` antes de medir. Não adicione segredos ou recibos.

```sh
python -B -X utf8 ci/rodada.py
```

Use `--serial` se a máquina ficar sobrecarregada. A rodada padrão usa três grupos independentes. Leia `recibos/rodada.json` e confira o commit e `alteracoes_locais`. O resumo guarda resultados, durações e códigos, sem copiar diálogos ou logs. Uma tentativa interrompida pode deixar `EM_EXECUCAO`.

| Resultado | O que fazer |
| --- | --- |
| `PASSOU` | As etapas locais foram aprovadas. Para promover regras, confira também as campanhas nos dois sistemas. |
| `PARCIAL` | Há teste sem cobertura. O modo local permite a lacuna e retorna 0. Para exigir o vínculo real, configure `SKILLS_REQUIRE_LINK=1` antes de executar. |
| `FALHOU` | Código 1. Repita a etapa indicada abaixo e verifique a causa antes de corrigir. |
| `PREPARO_INCOMPLETO` | Código 2. Complete o preparo indicado. A prática da seção 1 continua disponível. |

### Repetir uma etapa

| Comando na raiz | O que comprova |
| --- | --- |
| `python -B -X utf8 -m unittest discover -s ci -v` | Primeiro ciclo, recusa de sobrescrita, mutação e consistência dos relatórios |
| `python -B -X utf8 ci/matriz.py` | [Oito cenários](../fabrica/avaliacao/README.md) e rejeição de resultados ausentes ou inválidos |
| `python -B -X utf8 ci/catalogo.py --completo` | Suíte avançada, [provas e fuzzing](../fabrica/verificacao/README.md), testes básicos e todas as políticas, inclusive as seis em observação |
| `npm --prefix gerenciador-skills run verify` | Tipos, exportações, integração e duas jornadas de navegador |
| `npm --prefix eve run aceite` | Build, tipos, integração, 19 evals e quatro falhas intencionais na [contraprova](../eve/README.md#avaliações-dos-agentes) |
| `python -B -X utf8 ci/prontidao.py` | CLI e Eve durante uma escrita e depois da liberação. A rodada repete com a proteção removida em cópia e exige o erro específico. |
| `python -B -X utf8 ci/estabilidade.py --local` | [22 medições](../README.md#avaliar-uma-promoção) em cópia dos ambientes preparados |

O código 1 da etapa `contraprova-prontidao` só é aceito com o diagnóstico de prontidão indevida durante escrita. No Eve, a rodada original precisa passar inteira. Na contraprova, os quatro erros deliberados precisam corresponder aos casos e às asserções esperadas. Os agentes usam servidor real com modelo simulado e API local. A avaliação paga de linguagem e a indexação em serviço externo ficam fora desta rotina.

### Se algo der errado

| Sintoma | Próxima ação |
| --- | --- |
| Falha de DNS, pacote ou download | Verifique o acesso do ambiente e a versão do Python. Repita apenas o preparo afetado. Um download interrompido não comprova defeito do produto. |
| O navegador não inicia | Confirme que o preparo e a execução usam o mesmo usuário e o mesmo `PLAYWRIGHT_BROWSERS_PATH`, se configurado. Confira as dependências do sistema. |
| `SEM COBERTURA` e `EPERM` | O Windows pode impedir a criação de um vínculo de diretório. Confira o job do gerenciador com `SKILLS_REQUIRE_LINK=1` em ambiente compatível. |
| `Execução ocupada` | Aguarde o escritor terminar, consulte novamente e preserve os marcadores da execução. |
| O candidato mudou | Confira o diff. Se a mudança deve permanecer, candidate de novo e repita checagens, políticas e revisão. |
| Uma nova checagem invalidou a rodada | Gere a prévia e repita as políticas depois do último teste. Atualize a visão após a decisão. |

## 4. Faça o ciclo manual

Para reproduzir o exemplo sem o assistente, parta da prática salva na seção 1. Os comandos abaixo usam o alvo dessa prática e uma nova demanda chamada `calendario`. Em um produto real, troque o alvo, o ID, os critérios, os arquivos e os testes.

```sh
python -B -X utf8 fabrica/fluxo.py iniciar calendario --alvo recibos/aula/projeto --pedido "Validar datas no terminal"
```

Em `fabrica/execucoes/calendario/`, preencha `intent.md` com o objetivo e os limites. Em `spec.md` escreva `- [AC-1] Aceita 29/02/2024 e recusa 30/02/2024.` e em `plan.md` escreva `1. Conferir o calendário e as duas saídas no terminal.` Para risco crítico, siga o [contrato de contraprova](../fabrica/README.md#contraprova-de-um-critério-crítico).

```sh
python -B -X utf8 fabrica/fluxo.py planejar calendario --risco baixo
python -B -X utf8 fabrica/fluxo.py candidatar calendario datas.py test_datas.py
python -B -X utf8 fabrica/fluxo.py checar calendario AC-1 -- python -B -X utf8 -m unittest test_datas
python -B -X utf8 fabrica/fluxo.py visao-pr calendario
python -B -X utf8 fabrica/fluxo.py verificar-politicas calendario
```

Leia a prévia e os recibos. Se faltou prova, use `revisar calendario --decisao bloquear --evidencias "motivo"`. Apenas se os resultados sustentarem a aprovação, prossiga.

```sh
python -B -X utf8 fabrica/fluxo.py revisar calendario --decisao aprovar --evidencias "Calendário e formato conferidos no AC-1"
python -B -X utf8 fabrica/fluxo.py visao-pr calendario
python -B -X utf8 fabrica/fluxo.py prontidao calendario
```

Repita os dois testes do programa da seção 1 no destino. Se os resultados forem os previstos, registre a prova correspondente.

```sh
python -B -X utf8 fabrica/fluxo.py entregar calendario --ambiente local --referencia recibos/aula/projeto/datas.py --prova "Aceitou 29/02/2024 e recusou 30/02/2024"
python -B -X utf8 fabrica/fluxo.py fechar calendario --sinal "Duas saídas conferidas no destino"
python -B -X utf8 fabrica/fluxo.py orientar calendario --json
```

## 5. Aplique no seu projeto

1. Para um produto novo, use o repositório como modelo e clone a cópia. Para manutenção, parta da versão atual e preserve o trabalho local existente.
2. Identifique quem usa o produto, o resultado observável e um caso que deve falhar. Escolha as [práticas da fábrica](../.agents/skills/) conforme a necessidade.
3. Substitua os exemplos junto com seus testes, preparo, campanhas e [escopos das políticas](../fabrica/politicas.json). Um comando fora do escopo não oferece cobertura. O modo `--completo` exige todas as regras sem mudar o catálogo padrão.
4. Revise o diff, a visão do PR, os recibos e a estratégia de reversão. Neste workspace, inclua uma única cópia dos quadrinhos do TraceToon na descrição do PR, valide imagem e transcrição e confira a exibição antes do merge. Preserve as evidências e os vínculos com issues.
5. Confirme a autorização de publicação, os resultados no CI e o teste no destino antes de registrar a entrega externa. A geração de `pr-review.md` só cria um arquivo local.

[Publicar e confirmar a entrega](../CONTRIBUTING.md) · [Voltar à visão geral](../README.md) · [Operação da CLI](../fabrica/README.md) · [Agentes](../eve/README.md)
