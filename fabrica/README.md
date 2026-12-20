# Fábrica de software do SDLC

A fábrica registra uma demanda, o que foi entregue e as provas de que funciona. A CLI usa Python 3.10+ e a biblioteca padrão. Para alterar o motor, o catálogo ou os verificadores da fábrica, consulte o [preparo das ferramentas](verificacao/README.md) com Python 3.11+.

## Começar ou retomar

| Pedido | Entrada no Codex |
| --- | --- |
| Entrega completa | `$fabrica-software Entregue [resultado] em [alvo] e mostre a prova local.` |
| Continuar | `$fabrica-software Retome <id> a partir do que falta.` |
| Somente consultar | `$fabrica-guia Em que fase está <id> e o que falta?` |

As [skills](../.agents/skills/) estão na raiz do SDLC. Se abriu um repositório filho e elas não aparecem, use a raiz ou indique o caminho de [fabrica-software](../.agents/skills/fabrica-software/SKILL.md).

## Sugestões do pstack

Use o pstack como apoio opcional. Sugira uma ferramenta quando houver um problema concreto e diga qual evidência se espera dela. Se faltar o pacote, use os comandos da fábrica. A sugestão não instala ferramentas, não aprova o candidato e não autoriza publicação ou uso de serviços pagos.

| Quando usar | Sugestão | O que levar para a demanda |
| --- | --- | --- |
| Pedido ambíguo | `/sharpen` | Um exemplo de entrada, resultado esperado e limite do escopo em `spec.md` |
| Mudança de contrato ou estado | `/architect` | Alternativas, risco e decisão registrada com `decidir` |
| Correção de bug | `/tdd` | Teste que falha antes e passa depois da correção |
| Novo fluxo de interface | `/create-verification-skill` | Roteiro repetível em navegador com dados descartáveis |
| Regra crítica ou ordem de eventos | `/create-formal-verification-skill` | Propriedade, limites e contraprova comparada ao código real |
| Modelo TLA+ ou prova Lean 4 | `/statechart` | Caminho da violação ou grafo da prova, com resultados reproduzidos |
| Refatoração coberta por verificação | `/maintain-formal-verification-skill` ou `/maintain-verification-skill` | Correspondência atualizada entre código, modelo ou roteiro e a revisão testada |
| Ganho de desempenho alegado | `/benchmark-checklist` | Medidas antes e depois sob as mesmas condições |
| Alteração de componente compartilhado | `/blast-radius` | Consumidores afetados e testes de regressão na revisão |
| Defeito recorrente após entrega | `/correct` | Caso que reproduz o erro e uma proteção permanente |

A [biblioteca de skills](../gerenciador-skills/README.md) reúne exemplos e alternativas. Confira a disponibilidade no cliente em uso. A CLI continua sendo a fonte da fase e dos impedimentos. Registre os testes aplicáveis em `checar` e repita `verificar-politicas` depois da última checagem.

Experimente a sugestão com `python -B -X utf8 fabrica/fluxo.py orientar piloto-guia --situacao bug --json`. Substitua o ID pela sua demanda. As situações disponíveis são bug, formal, compartilhado, desempenho, requisito, contrato, interface, estado, refatoracao e recorrencia. Sem a opção, a resposta permanece igual. O campo `sugestao_pstack` inclui motivo, evidência e alternativa local. Se o catálogo da raiz estiver ausente ou incompatível com a versão revisada, o identificador fica nulo. Confirme a invocação no cliente. A presença de uma ficha não comprova instalação.

## Acompanhar a execução

`python -B -X utf8 fabrica/fluxo.py orientar <id> --json` consulta a fase, os impedimentos, o próximo passo e a referência da entrega sem alterar o estado. Na fase `pronta`, confira `pronta_para_entrega`, pois um arquivo pode ter mudado. Para o histórico completo, use `status <id> --json`. Os artefatos ficam em `fabrica/execucoes/<id>/`.

## Operação

Escolha as referências conforme a tarefa. Uma consulta termina com a orientação. Um pedido de planejamento termina com o plano registrado. A sequência abaixo mostra uma entrega completa pelo catálogo padrão.

| Referência | Resultado esperado |
| --- | --- |
| [Especificar](../.agents/skills/fabrica-especificar/SKILL.md) | `intent.md` com objetivo, público e limites. `spec.md` com um resultado observável por linha, como `- [AC-1] Rejeita datas inválidas.` Crie `plan.md` com uma lista de próximos passos ou a seção `## Próximos Passos`. |
| [Construir](../.agents/skills/fabrica-construir/SKILL.md) | Candidato com os arquivos materiais da entrega, incluindo testes e configuração alterados, relativos ao alvo. Use `decidir` para escolhas relevantes à manutenção. |
| [Verificar](../.agents/skills/fabrica-verificar/SKILL.md) | Cada critério tem prova que falharia diante de resultado incorreto. A revisão aprova ou bloqueia com justificativa. A visão de PR mostra a decisão, os critérios e as políticas. |
| [Entregar](../.agents/skills/fabrica-entregar/SKILL.md) | Resultado acessível e testado no destino, com referência, prova e sinal de operação. |

Exemplo de entrega local com um critério. O alvo `projeto` já existe. Use `<comando> --help` para as opções de cada ação.

```powershell
python -B -X utf8 fabrica/fluxo.py iniciar datas --alvo projeto --pedido "Rejeitar datas inválidas"
# Preencha intent.md, spec.md e plan.md na pasta da execução.
python -B -X utf8 fabrica/fluxo.py planejar datas --risco baixo
# Implemente no alvo. O teste deve conferir o comportamento do produto.
python -B -X utf8 fabrica/fluxo.py candidatar datas datas.py test_datas.py
python -B -X utf8 fabrica/fluxo.py checar datas AC-1 -- python -B -X utf8 -m unittest test_datas
python -B -X utf8 fabrica/fluxo.py visao-pr datas
python -B -X utf8 fabrica/fluxo.py verificar-politicas datas
python -B -X utf8 fabrica/fluxo.py revisar datas --decisao aprovar --evidencias "AC-1 passou e as políticas foram atendidas"
python -B -X utf8 fabrica/fluxo.py visao-pr datas
# Disponibilize o resultado e teste o fluxo principal no destino.
python -B -X utf8 fabrica/fluxo.py entregar datas --referencia "projeto/datas.py" --prova "A CLI recusou 30/02 e aceitou 28/02"
python -B -X utf8 fabrica/fluxo.py fechar datas --sinal "Validação local concluída"
```

A consulta de prontidão retorna 2 se detectar edição ativa ou mudança do estado durante a leitura. Aguarde a escrita e consulte outra vez. A leitura não reserva a entrega. O comando entregar verifica as condições novamente sob exclusão de escrita.

## Verificação

`checar` roda no alvo. O limite padrão por comando é 120 s. Para ajustá-lo, use `checar <id> --timeout 300 AC-1 -- <comando...>`. O recibo em `evidencias/` guarda duração, limite, código e trechos da saída. Tempo excedido gera código interno 124. Comando indisponível ou mudança nos arquivos protegidos durante o teste gera 125.

Vale o último recibo de cada critério para o candidato atual. Agrupe os testes de um mesmo critério no mesmo comando. Corrija a causa da falha antes de tentar de novo. Se depender de acesso, de decisão humana ou de um recurso ausente, informe o impedimento.

**Uma rodada de políticas após os testes.** Cada `checar` posterior invalida a rodada. A primeira `visao-pr` inclui a prévia no escopo da política de Markdown. A segunda atualiza `pr-review.md` com a decisão e o recibo da rodada. Cada geração valida o Markdown. A visão é um retrato do momento em que foi gerada.

O [catálogo](politicas.json) bloqueia falhas `enforced` e sinaliza `shadow`. Por exemplo, `POL-NO-NOOP-VERIFIER` identifica comandos triviais. A qualidade da asserção ainda depende do teste. Use `verificar-politicas <id> --politicas <arquivo>` para trocar de catálogo. O caminho é relativo à raiz e a escolha persiste. Apenas políticas dispensáveis admitem `dispensar <id> --politica <POL-ID> --motivo "<justificativa>"` para a versão atual.

### Contraprova de um critério crítico

Quando um erro puder passar por um teste superficial, descreva a falha que o verificador precisa detectar. Uma linha como `- [AC-2] [crítico] O total de cada local coincide com a soma de sobreviventes e vítimas.` ativa esse requisito em `planejar`. O marcador `[critico]` também funciona. Registre o verificador, dados de teste e produto em `candidatar`. Planos antigos continuam válidos. Replaneje para adotar o marcador.

Exemplo para o alvo `.` na raiz do SDLC, com o ambiente do [simulador](../simulador-tsunami/README.md) preparado.

```powershell
python -B -X utf8 fabrica/fluxo.py checar <id> --contraprova "Totais por local inconsistentes" AC-2 -- python -B -X utf8 simulador-tsunami/verificar_mutacao.py
```

O mesmo comando roda com `FABRICA_CONTRAPROVA=0` no caso original e, se retornar zero, com `FABRICA_CONTRAPROVA=1` na variante defeituosa. O verificador é responsável por construir a variante em uma cópia temporária e aplicar o mesmo teste. A CLI exige código 1 e o diagnóstico indicado como última linha de stderr. Um teste que passe nos dois casos, uma falha de ambiente ou uma alteração nos arquivos declarados invalida a checagem. O limite de tempo vale por execução. O recibo reúne o resultado original, a contraprova, as durações e os trechos de saída. A revisão confere o hash desse recibo.

O [exemplo do simulador](../simulador-tsunami/verificar_mutacao.py) altera um único campo pela árvore sintática e confere a asserção específica no relatório do pytest. Na revisão, confira se o erro induzido representa o risco do critério. A CLI confere os resultados do verificador e depende dele para realizar a alteração correta.

### Políticas por projeto

Cada regra avalia os caminhos do candidato relativos à raiz do SDLC. A falta de uma dependência reprova uma regra `enforced` e gera aviso em uma regra `shadow`. Uma regra fora de escopo não executa comandos. Os critérios de aceite registrados com `checar` continuam bloqueantes.

**13 políticas obrigatórias e 6 em observação.** `POL-ARCHITECTURE` bloqueia importações estáticas diretas proibidas em `politicas.py` e `revisao_pr.py`. `POL-TYPECHECK` exige o compilador do gerenciador preparado com `npm ci` e aplica o tsconfig inclusive a mudanças isoladas em `.mts` e `.cts`. Ambas são obrigatórias sem dispensa. As três outras regras do gerenciador e as três do simulador continuam em `shadow`.

**Provas obrigatórias da fábrica.** `POL-TLA`, `POL-Z3` e `POL-FUZZ` são obrigatórias e não admitem dispensa. Em cada ambiente que verifica arquivos [dentro desses escopos](verificacao/README.md#uso-no-aceite), rode `python -B -X utf8 fabrica/verificacao/preparar.py` antes da primeira rodada e quando as dependências mudarem. O comando `verificar-politicas` executa as regras aplicáveis sem instalar ferramentas.

| Projeto | Verificações | Como repetir |
| --- | --- | --- |
| Fábrica | `POL-ARCHITECTURE` confere a direção dos imports estáticos entre motor, revisão e CLI. A suíte inclui [sequências de ações](test_modelo_fluxo.py) e interrupção durante gravação. | `python -B -X utf8 -m unittest discover -s fabrica -v` |
| [Provas e fuzzing da fábrica](verificacao/README.md) | `POL-TLA` explora as fases e reproduz entregas. `POL-Z3` verifica vigência e dispensas. `POL-FUZZ` compara a fábrica com o modelo de aceite. Cada uma exige a detecção de uma regressão simulada. | `python -B -X utf8 fabrica/verificacao/verificar.py` |
| [Gerenciador](../gerenciador-skills/README.md) | `POL-TYPECHECK`, `POL-DEAD-CODE`, `POL-INTEGRATION` e `POL-E2E` exercitam tipos, exportações internas, integração e Chromium isolado. | `npm --prefix gerenciador-skills run verify` |
| [Simulador](../simulador-tsunami/README.md) | `POL-TSUNAMI-TESTS` e `POL-PROPERTY-TESTS` exigem execução com asserções nos seis casos gerais e nos quatro cenários de conciliação. `POL-MUTATION` exige detecção da troca de coluna. | Com a venv ativa no projeto, use `python -B verificar_testes.py modelo`, `python -B verificar_testes.py propriedades` e `python -B -X utf8 verificar_mutacao.py`. |

## Risco e autorização

Para uma mudança local reversível, o pedido pode bastar. Em risco moderado, indique impacto e retorno. Em risco alto, como alteração de dados de produção, permissões ou custo relevante, confirme a decisão humana e registre a referência com `planejar <id> --risco alto --decisao "<referência>"`.

`revisar` e `entregar` conferem a integridade do plano, candidato, catálogo e recibos por SHA-256. Use `prontidao <id>` para uma conferência avulsa ou antes de publicar externamente. **Confirme autorização antes da publicação.** A CLI só registra a entrega já realizada, com `--ambiente externo --autorizacao "<referência>"`. Se o teste no destino falhar, preserve a prova e aplique o retorno cabível. Acompanhamento pendente cabe em `fechar --retorno`.

## Recuperação

| O que mudou | Como continuar |
| --- | --- |
| Intenção, especificação ou plano | Registre novo `planejar` e volte a candidatar. |
| Arquivos do candidato | Atualize `candidatar`. A nova versão exige novas provas e expira as dispensas. |
| Um recibo falhou, sumiu ou divergiu | Repita o critério afetado depois da correção e atualize as políticas. |
| Apenas o catálogo ou seu recibo | Atualize `verificar-politicas`. |
| Falta a ferramenta de uma política obrigatória da fábrica | Confira o detalhe no recibo de políticas, execute o [preparo](verificacao/README.md) e repita `verificar-politicas <id>`. |
| Revisão bloqueada | Resolva o impedimento apontado por `orientar`. Se houver várias pendências, consulte o campo `evidencias` da revisão em `status <id> --json`. |
| Marcador `.em-uso` | Aguarde a escrita. Se houve interrupção, confirme que o processo terminou antes de remover o marcador. |

## O que medir

A [avaliação local](avaliacao/README.md) compara falhas, recuperações e resultados de entregas sintéticas. Execute a suíte básica com `python -B -X utf8 -m unittest discover -s fabrica -v`. A [suíte adicional](verificacao/README.md#repetir-uma-campanha) usa o interpretador da `.venv` de verificação e testa também a integração do catálogo com os três motores.
