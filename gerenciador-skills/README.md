# Biblioteca de skills

Aplicação web local para descobrir, entender e gerenciar skills de agentes. O inventário reúne manifests, cópias, origens de projeto e exemplos. A listagem nativa do Codex confirma o que está habilitado no contexto consultado. O catálogo registra separadamente as descobertas em disco e os registros manuais de uso.

## Abrir no Windows

Use Node.js 24 ou superior. Na raiz deste projeto, rode os comandos abaixo e abra [Biblioteca de skills](http://127.0.0.1:4177).

```powershell
npm ci
npm run build
npm start
```

O servidor escuta em `127.0.0.1`. Encerre com `Ctrl+C`. O banco SQLite fica em `.local/` e é preservado entre execuções. Para usar outra porta, defina `SKILLS_PORT` antes de iniciar. `SKILLS_WORKSPACE` aponta a raiz do primeiro projeto. Em desenvolvimento, mantenha o servidor em execução e use `npm run dev` em outro terminal.

## Consultar e testar uma skill

1. Em **Catálogo**, busque por nome ou descrição e filtre por agente. Se houver cópias diferentes, selecione a origem que quer inspecionar. A listagem mostra a diferença entre descoberta nativa, arquivo em disco, desativação e cache.
2. Abra **Visão geral** para ler o manifesto e copiar uma invocação. Use **Exemplos** para ler os cenários documentados. No pstack, consulte também gatilhos, passos, resultados esperados e relações entre skills.
3. Abra o cliente no projeto correto e teste a invocação. No Codex, por exemplo, use `$fabrica-guia Em que fase está <id> e qual é o próximo passo?`. No Gemini, a ativação acontece a partir do pedido e a sessão oferece `/skills list` para inspecionar a descoberta. Nos clientes com comando de skill disponível, confira o nome de invocação exibido na sessão.
4. Depois do teste, registre o resultado e o agente na aba **Uso**. Cada registro é manual. Favoritas, notas e etiquetas ficam vinculadas ao nome da skill no catálogo local.

O pstack reaproveita 60 fichas e 120 exemplos em português da **Vila pstack**. As fichas de compatibilidade com MiniMax são avaliações do protótipo e aparecem com essa origem. Para reimportar os arquivos locais, use `npm run import:pstack`. A cópia local conferida corresponde ao commit `09970555` do repositório. [Vila voxel pstack](https://github.com/dandpb/vila-voxel-pstack)

## Explorar pacotes na Vila

Abra **Vila** na barra lateral, escolha um pacote e navegue pelos grupos. Selecione uma casa para ver a skill, os exemplos e quais skills ela chama. Alterne para a lista quando quiser ler todos os nomes de uma vez. **Abrir no catálogo** leva às cópias que existem no inventário.

A Vila pstack pode ser consultada em uma máquina que ainda não tem o pacote instalado. A Vila da fábrica organiza as skills do SDLC pelas etapas de especificação, construção, verificação e entrega.

## Origens e instalações

- **Origens** mostra os diretórios consultados e permite cadastrar outro checkout. A varredura lê pastas de skills conhecidas dentro dos projetos cadastrados, mais as fontes dos usuários e plugins no ambiente. Remover um projeto da lista retira sua origem da varredura.
- **Instalação** copia o pacote de uma skill para um destino pessoal ou de projeto de Codex, Claude Code ou Gemini CLI. Confira o caminho antes de confirmar. O aplicativo recusa sobrescrita e deixa para o cliente a descoberta na próxima sessão ou atualização do catálogo nativo. Um caminho compartilhado pode ser lido por mais de um agente.
- **Instalações** permite retirar e restaurar uma cópia instalada pelo aplicativo. A retirada guarda a cópia para recuperação local. Em caso de interrupção, o aplicativo confere o registro e a integridade do pacote antes de recuperar uma publicação concluída. Cópias preexistentes são administradas com seu instalador de origem.

O estado de uso fica no SQLite local. O inventário lê o conteúdo dos manifests como documentação, sem executar scripts. A aplicação guarda apenas registros de uso inseridos nela. Para investigações nativas, compare a listagem do Codex, o `/skill-doctor` do Claude Code em versões compatíveis e as ativações do Gemini quando houver telemetria configurada. Instalações em sessões remotas ou sincronizadas dependem do alcance do cliente. [Descoberta no Codex](https://learn.chatgpt.com/docs/build-skills) · [Skills no Claude Code](https://code.claude.com/docs/en/skills) · [Skills no Gemini CLI](https://geminicli.com/docs/cli/skills/)

## Verificar pelo fluxo da fábrica

O executor exige pelo menos 16 casos distintos aprovados em `exports.test.mjs`, incluindo erro de sintaxe, importação calculada e exportação órfã. A campanha de estabilidade esvazia essa suíte em uma cópia e exige a rejeição pelo motivo correto.

As jornadas de navegador e a persistência possuem planos de asserções independentes dos corpos dos testes. Se alterar uma jornada, revise o número de asserções esperadas e os controles da campanha. Um teste separado mede a deduplicação por vínculo de diretório. Em ambiente restrito a impossibilidade de criar o vínculo aparece como SEM COBERTURA. O CI usa SKILLS_REQUIRE_LINK=1 para exigir o vínculo real e a aprovação desse teste.

Com o Chromium instalado, use `npm run verify` para executar em sequência a checagem de tipos, a análise de exportações, os testes Node e as jornadas no navegador. O primeiro erro interrompe o comando. O TypeScript confere acessos por índice, variáveis e parâmetros sem uso.

`npm run check:exports` consulta os módulos do aplicativo, testes, ferramentas e arquivos `*.config.*` da raiz. Verifica membros acessados em namespaces e caminhos relativos literais ou guardados em constantes. Se um caminho calculado impedir a conclusão, a análise usa o diretório, prefixo e sufixo literais para listar apenas os alvos possíveis para revisão manual. Pressupõe interpolação sem travessia para diretórios superiores. Uma expressão totalmente desconhecida exige revisão ampla. As exportações sem consumidor fora desse conjunto continuam reprovando a verificação. Confira consumidores externos antes de remover uma exportação.

`npm test` e `npm run test:e2e` conferem os eventos de aprovação de cada caso essencial em [verificar-testes.mjs](tools/verificar-testes.mjs). Ao renomear casos, preserve os identificadores ou atualize essa lista. Os servidores filhos recebem apenas os perfis temporários definidos em [ambiente.ts](tests/ambiente.ts).

```powershell
npm run check
npm run check:exports
npm test
npm run build
npx playwright install chromium --only-shell
npm run test:e2e
```

Os testes HTTP usam diretórios e banco temporários, com inventário, exemplos, persistência e operações de instalação verificadas por caminhos reais.

### Catálogo e Vila no navegador

Após `npm ci`, instale o Chromium do Playwright uma vez por versão com o comando acima. Para exigir a aprovação das duas jornadas, rode `npm run test:e2e`. O teste compila a interface, inicia uma cópia do servidor em uma porta local livre e abre o Chromium sem janela. A pasta temporária em `tests/` contém os manifestos fictícios, o SQLite e o build da rodada. Ela é removida ao terminar. O teste dispensa o servidor pessoal, a descoberta nativa de agentes e os arquivos de `.local/`.

O roteiro verifica filtros, exemplos e origens no catálogo. Na Vila, segue uma relação para uma skill ausente, abre a cópia do pacote quando há uma homônima no projeto, troca de pacote, alterna para a lista e retorna ao catálogo em largura móvel. O fluxo de descoberta nativa em um ambiente já configurado continua disponível em [browser-flow.mjs](tests/browser-flow.mjs).
