# Como entregar uma mudança

A entrega termina no destino combinado. Para uma publicação no repositório, registre tanto o que a pessoa pediu quanto a prova de que a versão publicada atende ao pedido. Para praticar antes, siga o [primeiro ciclo](docs/primeiros-passos.md).

## Da intenção à revisão

| Etapa | Evidência para avançar |
| --- | --- |
| Entender | Identificador da demanda, público, problema, limites e resultado observável em `intent.md`. Procure uma issue existente antes de criar outra. |
| Especificar e planejar | Um `AC-N` por critério no `spec.md`, passos, risco, contraprovas e retorno em `plan.md`. Registre decisões que afetam o produto. |
| Construir | Branch a partir da base atual, alterações da demanda separadas das demais, documentação de uso e arquivos materiais incluídos em `candidatar`. |
| Testar | Para cada critério, registre em `checar` um comando reproduzível, o resultado e os limites. Em critérios críticos, inclua uma contraprova com o diagnóstico esperado. Teste os passos publicados em outra cópia. |
| Revisar | Gere `visao-pr`, execute `verificar-politicas` depois do último teste, examine os recibos, registre a decisão e atualize a visão. Se mudar o candidato, repita o ciclo afetado. |
| Publicar | Revise o diff, faça commit dos arquivos da demanda, confira `prontidao` e a autorização. Publique a branch e abra ou atualize o PR com a descrição abaixo. |
| Integrar | Confira a descrição renderizada, revisões, comentários, base, SHA e CI de Windows e Linux. Faça o merge apenas quando autorizado e validado. Não ignore uma proteção. |
| Confirmar | Confira o commit na branch de destino e o CI após o merge. Teste o resultado lá, registre `entregar` com referência, prova e autorização externa, depois `fechar` com sinal e acompanhamento. |

O [manual da CLI](fabrica/README.md) detalha os comandos. Uma prática declaradamente local termina com a prova local. Se o pedido incluir publicação, preserve essa prova e acompanhe a etapa externa até a confirmação. Se faltar uma autorização, informe a ação exata e o que continua pendente.

## Descrição do PR

Use o [modelo](.github/pull_request_template.md) ao criar ou atualizar o PR. Mantenha os títulos `## Intenção`, `## Documentação` e `## Evidências` com conteúdo próprio em cada seção. Preserve os vínculos com issues e as evidências existentes. Para cada critério, indique a mudança, o comando ou jornada, o resultado observado e o limite da prova. Explique como testar, onde começar a leitura e como desfazer a mudança. Quando a alteração não afetar o uso, justifique por que a documentação permanece válida.

Inclua **uma única imagem do TraceToon** no corpo, com texto alternativo iniciado por `TraceToon`, URL HTTPS estável e uma transcrição identificada por `Transcrição dos quadrinhos`. Use o idioma da descrição e a mudança verificada. Confira o roteiro, a imagem final e a transcrição. Use somente o gerador autorizado. Em caso de falha ou `skipped`, retome a mesma execução. Se o autor automático não iniciar, passe o pacote do roteiro a um autor independente.

Em `## Evidências`, você pode separar os resultados com subtítulos como `### AC-1`. Escreva a prova abaixo do subtítulo. Se o TraceToon gerar uma tag HTML de imagem, use o mesmo endereço no formato `![TraceToon e a mudança verificada](https://...)` e traduza o título da transcrição. Coloque a imagem em uma linha própria, sem recuo nem crases, substituindo a tag original.

O [controle da descrição](ci/descricao_pr.py) lê o texto do evento. Ele verifica a estrutura em Markdown, sem baixar imagens. **Abra o PR no GitHub** e confira se a imagem está visível uma vez, legível e fiel à transcrição. Se ela faltar, corrija a mesma descrição antes do merge. Uma exceção exige decisão explícita e continua sujeita às proteções do repositório.

## Pendências e melhoria contínua

Se houver trabalho necessário fora do escopo, pesquise as issues abertas e encerradas. Crie ou atualize uma issue com impacto, cenário reproduzível, comportamento esperado e critérios de aceite. Vincule-a ao PR. Use fechamento automático apenas para trabalho realmente resolvido. Não publique logs locais, caminhos pessoais, credenciais ou dados de clientes.

Uma falha de ambiente exige outra prova compatível. Por exemplo, se o vínculo de diretório for ignorado no Windows local, confira o teste obrigatório no CI para o mesmo conteúdo. Registre o limite local mesmo após o teste hospedado passar.
