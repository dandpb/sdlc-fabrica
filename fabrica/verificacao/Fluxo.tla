----------------------------- MODULE Fluxo -----------------------------
\* Uma demanda após "iniciar", catálogo ativo e comandos atômicos.
\* Guardas falsas e consultas deixam o estado intacto. A igualdade entre
\* hashes reais e hashes registrados é representada por "divergentes".
\* Candidatar uma seleção diferente cria uma geração sem provas herdadas.

CONSTANT IgnorarRecibos
ASSUME IgnorarRecibos \in BOOLEAN

Critico == "AC-2"
Criterios == {"AC-1", Critico}
Documentos == {"plano", "candidato"}
Rodada == {"catalogo", "politicas"}
Destinos == {"local", "externo"}
FasesRevisao == {"verificacao", "pronta"}
FasesEntrega == {"entregue", "fechada"}

VARIABLES fase, divergentes, originais, contraprova, politica, dispensa,
          aprovada, destino, autorizacao
vars == <<fase, divergentes, originais, contraprova, politica, dispensa,
          aprovada, destino, autorizacao>>

EmRevisao == fase \in FasesRevisao
CandidatoAtual == Documentos \cap divergentes = {}
PoliticasValidas ==
    /\ Rodada \cap divergentes = {}
    /\ politica = "passou" \/ (politica = "dispensavel" /\ dispensa)
AceitesValidos ==
    /\ originais = Criterios
    /\ contraprova
    /\ Criterios \cap divergentes = {}

Init ==
    /\ fase = "triagem"
    /\ divergentes = {}
    /\ originais = {}
    /\ contraprova = FALSE
    /\ politica = "pendente"
    /\ dispensa = FALSE
    /\ aprovada = FALSE
    /\ destino = "nenhum"
    /\ autorizacao = FALSE

NovaGeracao ==
    /\ divergentes' = {}
    /\ originais' = {}
    /\ contraprova' = FALSE
    /\ politica' = "pendente"
    /\ dispensa' = FALSE
    /\ aprovada' = FALSE
    /\ UNCHANGED <<destino, autorizacao>>

Planejar ==
    /\ fase \in {"triagem", "construcao"} \cup FasesRevisao
    /\ fase' = "construcao"
    /\ NovaGeracao
Candidatar ==
    /\ fase = "construcao" \/ EmRevisao
    /\ "plano" \notin divergentes
    /\ fase' = "verificacao"
    /\ NovaGeracao

\* Um arquivo pode ser alterado, removido ou restaurado byte a byte.
\* Um recibo de teste com falha já impede a revisão, mesmo se íntegro.
Alterar(item) ==
    /\ IF EmRevisao THEN
           item \in Documentos \cup originais \cup
                    (IF politica = "pendente" THEN {} ELSE Rodada)
       ELSE fase = "construcao" /\ item = "plano"
    /\ divergentes' = IF item \in divergentes THEN divergentes \ {item}
                       ELSE divergentes \cup {item}
    /\ UNCHANGED <<fase, originais, contraprova, politica, dispensa,
                   aprovada, destino, autorizacao>>

\* O último resultado de cada critério substitui o anterior. A contraprova
\* só confirma se a cópia defeituosa falhar com o diagnóstico esperado.
Checar(ac, sucesso, detectou) ==
    /\ EmRevisao /\ CandidatoAtual
    /\ detectou => (ac = Critico /\ sucesso)
    /\ fase' = "verificacao"
    /\ originais' = IF sucesso THEN originais \cup {ac} ELSE originais \ {ac}
    /\ contraprova' = IF ac = Critico THEN detectou ELSE contraprova
    /\ divergentes' = divergentes \ ({ac} \cup Rodada)
    /\ politica' = "pendente"
    /\ aprovada' = FALSE
    /\ UNCHANGED <<dispensa, destino, autorizacao>>

\* Uma nova rodada substitui o recibo de políticas mesmo na fase pronta.
\* "passou" inclui avisos. "dispensavel" agrega violações dispensáveis.
VerificarPoliticas(resultado) ==
    /\ EmRevisao /\ CandidatoAtual
    /\ politica' = resultado
    /\ divergentes' = divergentes \ Rodada
    /\ UNCHANGED <<fase, originais, contraprova, dispensa, aprovada,
                   destino, autorizacao>>
Dispensar ==
    /\ fase = "verificacao" /\ CandidatoAtual
    /\ dispensa' = TRUE
    /\ UNCHANGED <<fase, divergentes, originais, contraprova, politica,
                   aprovada, destino, autorizacao>>

\* Contrato de auditoria aplicado no instante de cada decisão. Depois de
\* aprovar, a fase pode continuar "pronta" mesmo com evidência vencida.
EvidenciaCompleta ==
    /\ divergentes = {}
    /\ \A ac \in Criterios : ac \in originais /\ (ac = Critico => contraprova)
    /\ politica \in (IF dispensa THEN {"dispensavel", "passou"} ELSE {"passou"})
Aprovar ==
    /\ EmRevisao /\ CandidatoAtual /\ AceitesValidos /\ PoliticasValidas
    /\ fase' = "pronta"
    /\ aprovada' = EvidenciaCompleta
    /\ UNCHANGED <<divergentes, originais, contraprova, politica, dispensa,
                   destino, autorizacao>>
Bloquear ==
    /\ EmRevisao /\ CandidatoAtual
    /\ fase' = "verificacao"
    /\ aprovada' = FALSE
    /\ UNCHANGED <<divergentes, originais, contraprova, politica, dispensa,
                   destino, autorizacao>>

\* A autorização indica a presença da referência textual na CLI.
\* IgnorarRecibos injeta só a regressão na revalidação dos recibos de AC.
Entregar(ambiente, referencia) ==
    /\ fase = "pronta" /\ CandidatoAtual /\ PoliticasValidas
    /\ originais = Criterios /\ contraprova
    /\ IgnorarRecibos \/ Criterios \cap divergentes = {}
    /\ ambiente = "externo" => referencia
    /\ fase' = "entregue"
    /\ destino' = ambiente
    /\ autorizacao' = referencia
    /\ UNCHANGED <<divergentes, originais, contraprova, politica, dispensa, aprovada>>
Fechar ==
    /\ fase = "entregue"
    /\ fase' = "fechada"
    /\ UNCHANGED <<divergentes, originais, contraprova, politica, dispensa,
                   aprovada, destino, autorizacao>>

Next ==
    \/ Planejar \/ Candidatar
    \/ \E item \in Documentos \cup Rodada \cup Criterios : Alterar(item)
    \/ \E ac \in Criterios, ok \in BOOLEAN, detectou \in BOOLEAN :
         Checar(ac, ok, detectou)
    \/ \E r \in {"passou", "dispensavel", "bloqueio"} : VerificarPoliticas(r)
    \/ Dispensar \/ Aprovar \/ Bloquear
    \/ \E ambiente \in Destinos, ref \in BOOLEAN : Entregar(ambiente, ref)
    \/ Fechar
    \/ fase = "fechada" /\ UNCHANGED vars

Spec == Init /\ [][Next]_vars

Tipos ==
    /\ fase \in {"triagem", "construcao"} \cup FasesRevisao \cup FasesEntrega
    /\ divergentes \subseteq Documentos \cup Rodada \cup Criterios
    /\ originais \subseteq Criterios
    /\ contraprova \in BOOLEAN /\ (contraprova => Critico \in originais)
    /\ politica \in {"pendente", "passou", "dispensavel", "bloqueio"}
    /\ dispensa \in BOOLEAN /\ aprovada \in BOOLEAN /\ autorizacao \in BOOLEAN
    /\ destino \in Destinos \cup {"nenhum"}
RevisaoIntegra == aprovada = (fase \in FasesEntrega \cup {"pronta"})
EntregaIntegra == fase \in FasesEntrega => (aprovada /\ EvidenciaCompleta)
DestinoValido ==
    /\ (fase \in FasesEntrega) = (destino \in Destinos)
    /\ destino = "externo" => autorizacao
FechamentoDefinitivo == [][fase = "fechada" => UNCHANGED vars]_vars

\* Em execuções separadas, a violação de cada sentinela fornece o caminho
\* até o fechamento correspondente. Uma prova sem entrega seria vacuosa.
NuncaFechada == fase # "fechada"
NuncaFechadaLocal == NuncaFechada \/ destino # "local"
NuncaFechadaExterna == NuncaFechada \/ destino # "externo"
========================================================================
