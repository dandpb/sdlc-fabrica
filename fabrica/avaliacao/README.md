# Avaliação contínua da fábrica

Execute na raiz do SDLC com Python 3.10 ou superior.

```powershell
python -B -X utf8 fabrica/avaliacao/avaliar.py --saida matriz.json
python -B -X utf8 -m unittest discover -s fabrica -v
```

A bateria usa a CLI real e o catálogo atual em uma pasta temporária por cenário. Cada comando da CLI abre um processo novo. Os verificadores comparam saídas do produto com resultados definidos na fixture. O relatório JSON guarda comandos, códigos esperados e observados, trechos da saída, fase final, duração, número de candidatos, checagens, critérios e arquivos. Ele inclui os hashes do fluxo, do catálogo e da própria bateria.

## Cenários

| Cenário | O que deve acontecer |
| --- | --- |
| `entrega-pequena` | Uma CLI converte três títulos com acentos e pontuação e conclui a entrega local. |
| `recuperacao-media` | Um resumo incorreto falha no critério de soma. A retomada recupera o bloqueio e exige evidências novas para o candidato corrigido. |
| `entrega-grande` | Dois lotes de 120 e 7 movimentos exercitam quatro critérios. O segundo lote reprova saldos e alertas fixos. A CLI exige uma referência textual no plano de risco alto. O cenário usa uma autorização fictícia, confere o PR após aprovação e executa o smoke local. |
| `tempo-excedido` | A checagem com limite de um segundo registra código 124. A última checagem válida desbloqueia o aceite. |
| `verificador-trivial` | A política reprova um comando trivial com saída 0. Um verificador que lê o produto permite retomar o fluxo. |
| `catalogo-e-autorizacao` | Uma mudança no catálogo invalida a prontidão. O registro de entrega externa exige referência de autorização. |
| `evidencia-ausente-na-revisao` | Remover o recibo impede aprovação. A visão de PR identifica o AC afetado e uma nova checagem recupera o fluxo. |
| `evidencia-alterada-apos-revisao` | Editar o recibo invalida prontidão e entrega. A visão de PR exibe a divergência e a rechecagem permite nova aprovação. |

Use `--caso` para reproduzir um cenário. Use `--origem` para medir outra cópia dos quatro arquivos da fábrica com a mesma bateria e `--saida` para guardar um resultado com nome próprio. O retorno `0` indica que todos os cenários selecionados passaram. O retorno `1` indica falha de cenário ou erro de execução. O retorno `2` indica erro de entrada ou gravação do relatório.

## Comparar e revisar

Compare rodadas com os mesmos cenários, hashes da bateria e ambiente. Uma aprovação que passou a falhar indica regressão. Se a bateria mudou, use `--origem` para medir a versão anterior com os novos casos.

Para avaliar uma mudança, guarde o JSON, o resultado da suíte e os limites do ensaio. Corrija falhas reproduzíveis e repita os casos afetados com a mesma referência. Se o bloqueio persistir sem nova hipótese, registre o comando e o que falta resolver. Uma nota, por si só, não justifica outra rodada.

Uma revisão independente é útil ao mudar o critério de aprovação, investigar um falso positivo ou avaliar uma entrega de maior risco. Peça uma contraprova concreta. Quando a rodada tiver protocolo próprio de revisão, registre as evidências e as notas solicitadas em `resultados/<nome-do-json>-revisao.md`.
