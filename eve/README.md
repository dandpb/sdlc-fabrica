# Eve na fábrica

O coordenador consulta a fábrica Python em modo de leitura, escolhe um dos quatro especialistas e devolve a situação da demanda. O OpenRAG é uma fonte opcional de documentos. A fábrica e seu catálogo continuam executáveis sem este diretório.

## Experimentar

Use Python 3.12 no PATH e Node.js 24. Na raiz do repositório, rode

```sh
npm --prefix eve ci
npm --prefix eve run dev
```

Abra o endereço local exibido pelo Eve. O canal usa autenticação de desenvolvimento. Mantenha o servidor restrito à máquina local. Experimente `consultar piloto-guia` para ler o exemplo fechado e `buscar validade das evidências` para testar a busca. Sem configuração, a segunda consulta devolve `DESATIVADO`.

Por padrão o modelo é determinístico. Ele aceita os dois comandos acima, devolve dados estruturados e uma orientação predefinida por função. Para usar linguagem livre, copie [o exemplo](.env.example) para `eve/.env.local`, informe `FABRICA_MODELO` com um modelo OpenAI disponível na sua conta e preencha `OPENAI_API_KEY`. Reinicie o servidor. Isso pode gerar custos e enviar ao provedor pedidos, resumos de execução e trechos recuperados. Use somente dados autorizados. `FABRICA_OFFLINE=1` força o modelo simulado. A busca documental tem configuração independente.

## Quem faz o quê

| Situação da demanda | Especialista | Orientação |
|---|---|---|
| Triagem | [Especificação](agent/subagents/especificacao/instructions.md) | Delimitar o pedido e definir critérios testáveis |
| Construção | [Desenvolvimento](agent/subagents/desenvolvimento/instructions.md) | Escolher arquivos, testes e reversão |
| Bloqueio na verificação ou prontidão | [Verificação](agent/subagents/verificacao/instructions.md) | Identificar critérios sem prova válida e sugerir nova checagem |
| Aguardando revisão, pronta, entregue ou fechada | [Revisão](agent/subagents/revisao/instructions.md) | Distinguir decisão, autorização e histórico |

[A ferramenta de análise](agent/tools/analisar_entrega.ts) chama `orientar` e `status` em JSON, compara fase e último evento, filtra referências pelo candidato e delega pelo fluxo do Eve. Se os dados divergirem ou a CLI falhar, devolve `INCONCLUSIVA` sem delegar. O caminho de um recibo, por si só, não comprova integridade. Confirme uma decisão de entrega com `python -B fabrica/fluxo.py prontidao ID` na raiz. O agente não recebe ferramentas de escrita, aprovação, shell ou publicação.

Por padrão a raiz dos dados é a pasta acima de `eve/`. Para outra cópia compatível, configure `FABRICA_RAIZ` com o caminho absoluto da pasta que contém `fabrica/execucoes` e `FABRICA_PYTHON` com o executável Python. A CLI usada é sempre a deste template.

## Conectar o OpenRAG

Use uma instância OpenRAG com API v1. Configure `OPENRAG_URL` com a origem HTTPS ou HTTP local, por exemplo `http://127.0.0.1:3081`, e `OPENRAG_API_KEY` com permissão de busca. Reinicie o Eve. A consulta usa `POST /v1/search` e retorna até três fontes com nome e trecho de até 600 caracteres. `SEM_RESULTADOS` indica busca vazia. `INDISPONIVEL` indica falha, resposta inválida ou configuração incompleta. Documentos contextualizam uma decisão. O veredito vem da CLI.

Para carregar [o exemplo de aceite](conhecimento/fabrica-aceite.txt) numa instância de testes, use uma chave com permissão de ingestão e consulta de tarefas e execute `npm --prefix eve run indexar`. Esse comando envia o arquivo de exemplo, consulta a tarefa e procura o marcador `FAB-ACEITE-01` na busca. A ingestão é explícita e pode gerar duplicatas se repetida. Volte a usar uma chave de leitura no agente. O template não instala nem hospeda o servidor OpenRAG.

## Avaliações dos agentes

```sh
npm --prefix eve run build
npm --prefix eve run verify
npm --prefix eve run contraprova
```

O [CI dos agentes](../.github/workflows/eve.yml) roda em Windows e Linux, separado do catálogo da fábrica. `verify` verifica tipos, executa os testes de integração e chama `eve eval --strict`. Para rodar só os evals, use `npm --prefix eve run eval`.

- [Entrega](evals/entrega.eval.ts) cobre nove situações da CLI, incluindo candidato substituído, recibo alterado e demanda ausente. Confere o resultado da ferramenta, a sessão do especialista, o envio e o conteúdo da resposta.
- [Contexto](evals/contexto.eval.ts) cobre busca com fonte, busca vazia, falha, identificador inválido e uma conversa em que a entrega continua bloqueada após consultar um documento.
- A contraprova preserva deliberadamente o recibo que o caso `entrega/0005` espera encontrar adulterado. O comando exige que somente esse caso reprove pelo veredito incorreto. Uma queda do servidor, um caso ausente ou ignorado também reprova a execução do comando.

Os testes usam um servidor Eve real, demandas temporárias geradas pela CLI, modelo simulado e uma API HTTP local de teste. Medem contratos e roteamento. A qualidade das respostas livres de um modelo comercial requer avaliação separada. O CI publica somente `avaliacao.json` e `contraprova.json` por 14 dias. Mantenha as conversas, credenciais e rastros em `.eve/` e `.env.local` fora do Git.
