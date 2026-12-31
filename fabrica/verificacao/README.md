# Provas e fuzzing da fábrica

Na raiz do SDLC, prepare uma vez com Python 3.11 ou superior e execute as três verificações.

```powershell
python -B -X utf8 fabrica/verificacao/preparar.py
python -B -X utf8 fabrica/verificacao/verificar.py
```

O preparo baixa as dependências fixadas em [requirements.txt](requirements.txt) e o JAR do TLC 2.19. Os hashes de instalação estão no arquivo de requisitos e em [preparar.py](preparar.py). Java, Z3 e Hypothesis ficam na `.venv` local e o JAR em `.tools`. O ambiente testado é Windows x64 com Python 3.14. A CLI principal continua usando apenas a biblioteca padrão. As verificações rodam localmente, sem downloads e sem publicar nada.

## O que fica demonstrado

| Motor | Verificação | Erro introduzido apenas no controle |
| --- | --- | --- |
| [TLA+ e TLC](Fluxo.tla) | Examina todos os estados alcançáveis do modelo definido em [Fluxo.cfg](Fluxo.cfg). Verifica integridade na aprovação e na entrega, referência de autorização externa e fechamento definitivo. | Ignorar recibos alterados na entrega viola `EntregaIntegra`. A fábrica real precisa rejeitar a mesma entrega e preservar o estado. |
| [Z3](provar_z3.py) | Prova por indução que as comparações entre sequências concordam com a validade da rodada e da dispensa. Compara a decisão com o método Python em 90 históricos sintéticos. | Uma dispensa da geração anterior liberaria outra candidatura com os mesmos arquivos. O solver fornece uma testemunha e o método real precisa recusar esse caso. |
| [Hypothesis](fuzz_fluxo.py) | Compara código de retorno e fase a cada ação com o [modelo de aceite](../test_modelo_fluxo.py). Também confere o arquivo de estado nas recusas sem registro e nas consultas de prontidão. | Desconsiderar uma checagem posterior permite aprovar com políticas vencidas. A trilha reduzida precisa reproduzir a diferença somente na variante defeituosa. |

**Alcance das provas.** O TLC considera uma demanda, seis fases, dois critérios com um crítico, catálogo ativo e comandos sequenciais. Cada nova seleção de arquivos reinicia a geração. Conjuntos representam divergências de conteúdo. Duas buscas adicionais exigem que os fechamentos local e externo sejam alcançáveis. O [replay](repetir_trilha.py) executa essas duas trilhas e o contraexemplo com a classe `Execucao`, arquivos temporários e um verificador de soma em outro processo. A entrega externa é um registro simulado.

A prova do Z3 usa inteiros sem limite fixo, eventos ordenados, uma regra e um conjunto de arquivos por vez, com catálogo obrigatório e evidências íntegras. Cada obrigação primeiro exige hipóteses satisfatíveis. Uma resposta inconclusiva do solver falha a execução. Os 90 casos concretos incluem dispensas de outra regra, de outros arquivos e de uma candidatura anterior.

O fuzzing grava a execução, os recibos e os arquivos em diretórios temporários. Só o processo externo do produto é simulado. Seis sequências fixas exercitam entregas, recandidatura, alterações de recibos comuns e críticos, troca do catálogo e contraprovas ineficazes. O gerador soma sequências válidas e inválidas. O limite padrão é de 40 exemplos por variante, com semente `20261213`. Os resultados são amostras. Concorrência, falhas de infraestrutura e equivalência de todo o programa Python com os modelos ficam fora das provas.

## Repetir uma campanha

```powershell
python -B -X utf8 fabrica/verificacao/verificar.py tla
python -B -X utf8 fabrica/verificacao/verificar.py z3
python -B -X utf8 fabrica/verificacao/verificar.py fuzz --semente 713 --exemplos 300 --saida campanha-713.json
.\fabrica\verificacao\.venv\Scripts\python.exe -B -X utf8 -m unittest discover -s fabrica/verificacao -v
```

A saída JSON separa `original` e `controle`. O comando retorna zero quando a versão normal passa e o controle detecta o erro previsto. Qualquer falha de preparação, resultado inesperado ou controle ineficaz retorna 2. Use um arquivo novo em `--saida`. O número de trilhas distintas pode ser menor que a soma dos exemplos e dos casos fixos. Uma mesma trilha pode surgir em mais de uma campanha.

Para repetir uma diferença, use as ações de `testemunha` ou do diagnóstico. Hypothesis reduz o exemplo e o verificador remove ações individuais enquanto preserva a diferença. A sequência obtida pode ter outras reduções que exigem retirar mais de uma ação ao mesmo tempo.

```powershell
$python = ".\fabrica\verificacao\.venv\Scripts\python.exe"
& $python -B -X utf8 fabrica/verificacao/fuzz_fluxo.py --reproduzir planejar candidatar ok2 politicas ok1 aprovar
& $python -B -X utf8 fabrica/verificacao/fuzz_fluxo.py --reproduzir planejar candidatar ok2 politicas ok1 aprovar --mutante
```

O primeiro replay retorna 0. O segundo retorna 1 porque a checagem `ok1` venceu a rodada feita em `politicas`, mas a variante defeituosa ainda aprova.

## Uso no aceite

O [catálogo padrão](../politicas.json) exige `POL-TLA`, `POL-Z3` e `POL-FUZZ` em modo `enforced`, sem dispensa. As três regras se aplicam a mudanças em `fabrica/fluxo.py`, `fabrica/politicas.py`, `fabrica/politicas.json` e nos arquivos compartilhados deste diretório (`preparar.py`, `requirements.txt`, `verificar.py` e `test_integracao.py`). Arquivos específicos acionam só o motor correspondente. Por exemplo, `Fluxo.cfg` aciona o TLC e `fabrica/test_modelo_fluxo.py` aciona o fuzzing. Um candidato restrito a outro projeto fica fora dos três escopos.

Em cada ambiente de desenvolvimento ou integração que avalie esses arquivos, execute o preparo com Python 3.11+ antes da primeira verificação e ao atualizar dependências. O comando `verificar-politicas <id>` exige que o original passe e que o controle detecte o erro previsto. Ambiente ausente, falha do comando ou tempo excedido bloqueiam a aprovação. Confira o recibo em `evidencias/politicas-*.json`, corrija a causa e repita a rodada.

A política de fuzzing mantém o limite padrão de 40 exemplos por variante. Execute [campanhas ampliadas](#repetir-uma-campanha) separadamente. Uma execução avulsa de `verificar.py` ajuda no diagnóstico. A fábrica usa o recibo de `verificar-politicas` para liberar o candidato.

No [protocolo de contraprova](../README.md#contraprova-de-um-critério-crítico), a fábrica seleciona uma variante por vez com `FABRICA_CONTRAPROVA`. Use um motor por critério. A variante 0 valida o original. Apenas a variante 1 com erro induzido confirmado devolve código 1 e o diagnóstico exato. O exemplo supõe alvo `.` e os três critérios críticos do plano desta verificação.

```powershell
python -B -X utf8 fabrica/fluxo.py checar <id> --timeout 270 --contraprova "TLC detectou entrega com recibo inválido" AC-1 -- python -B -X utf8 fabrica/verificacao/verificar.py tla
python -B -X utf8 fabrica/fluxo.py checar <id> --contraprova "Z3 detectou dispensa de outra versão" AC-2 -- python -B -X utf8 fabrica/verificacao/verificar.py z3
python -B -X utf8 fabrica/fluxo.py checar <id> --contraprova "Fuzzing detectou política desatualizada" AC-3 -- python -B -X utf8 fabrica/verificacao/verificar.py fuzz
```

## Propriedades adicionais com Blood

No Ubuntu ou WSL, com Python 3.12, Blood 0.0.28 e Clang 18 no PATH, rode na raiz do repositório:

```bash
python3 -B -m unittest fabrica.verificacao.test_blood
```

A integração é opcional na descoberta de testes. Para exigir a ferramenta, use diretamente `bash fabrica/verificacao/blood/run.sh`. O ensaio roda em pasta temporária e imprime o caminho dos resultados. Não instala dependências ou toca nas execuções cadastradas.

O modelo compacto compara códigos e fases, passo a passo, com o modelo independente de `test_modelo_fluxo.py`. A primeira divergência interrompe o ensaio com a sequência que a provocou. Os tempos cobrem apenas o cálculo em memória. A suíte também executa os dois testes do fluxo em disco e 1.024 sementes da regra de renovação de políticas. A contraprova preserva indevidamente a aprovação de políticas após uma nova checagem e exige que a semente zero falhe. O fluxo real deve recusar a aprovação, preservar o estado e aceitar a entrega depois da renovação.

TLC, Z3 e fuzzing continuam obrigatórios nos respectivos escopos. A concordância entre modelos não atesta autorização externa ou validade de todos os recibos.
