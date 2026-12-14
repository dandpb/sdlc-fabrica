# Simulador ABM: Cidade Costeira diante de um Tsunami Previsível

Simulação Baseada em Agentes (**Agent-Based Modeling — ABM**) desenvolvida em Python com **Mesa 3** e painel interativo em **Streamlit**. O modelo representa uma cidade costeira de **1.000 habitantes** que recebe o aviso de que um tsunami atingirá a região em **50 anos**, permitindo explorar como crença, boatos, influência social, discursos políticos, eventos climáticos extremos e impostos municipais moldam a preparação coletiva e a taxa final de sobrevivência.

---

## Arquitetura do Projeto

```text
simulador-tsunami/
├── model.py              # Núcleo ABM em Mesa 3 (HabitanteAgent, CidadeTsunamiModel, DataCollector)
├── app.py                # Painel de controle interativo em Streamlit + gráficos Altair
├── verificar_mutacao.py  # Contraprova em cópias temporárias do modelo
├── requirements.txt      # Dependências do projeto
├── README.md             # Documentação técnica e estrutura de dados
└── tests/
    ├── test_model.py     # Invariantes, sensibilidade e UI (AppTest)
    └── test_propriedades.py  # Conciliação dos totais e da ocupação
```

---

## Estrutura de Dados

### 1. Parâmetros de Entrada (`ParametrosSimulacao`)

| Campo | Tipo | Padrão | Descrição |
| :--- | :--- | :--- | :--- |
| `num_habitantes` | `int` | `1000` | População inicial da cidade costeira. |
| `horizonte_anos` | `int` | `50` | Número de rodadas anuais antes do impacto do tsunami. |
| `custo_obras` | `float` | `1.0` | Multiplicador global do custo de obras privadas e públicas. |
| `taxa_crenca_inicial` | `float` | `0.45` | Crença média inicial no alerta (`ceticismo` inicial médio = `1 - taxa_crenca_inicial`). |
| `frequencia_eventos_climaticos` | `float` | `0.18` | Probabilidade anual de ocorrer um evento costeiro extremo. |
| `taxa_imposto_municipal` | `float` | `0.05` | Alíquota anual sobre a renda destinada ao fundo municipal de infraestrutura. |
| `nivel_boatos_inicial` | `float` | `0.30` | Intensidade inicial de boatos/desinformação (`[0.05, 0.95]`). |
| `prob_discurso_pro_prevencao` | `float` | `0.55` | Probabilidade base de eleição de prefeitos pró-prevenção. |
| `num_vizinhos_sociais` | `int` | `8` | Tamanho da rede social local de cada habitante. |
| `coletar_historico_agentes` | `bool` | `False` | Se `True`, registra atributos individuais ano a ano no `DataCollector`. |
| `seed` | `int \| None` | `42` | Semente para reprodutibilidade determinística via `self.rng`. |

### 2. Atributos do Agente (`HabitanteAgent`)

| Atributo | Tipo | Intervalo / Valores | Papel no Modelo |
| :--- | :--- | :--- | :--- |
| `unique_id` | `int` | `1 .. N` | Identificador atribuído automaticamente pelo Mesa 3. |
| `idade` | `int` | `18 .. 85` | Idade do habitante (com sucessão familiar ao ultrapassar 85 anos). |
| `renda` | `float` | `15.0 .. 350.0` | Renda anual em milhares de R$ (distribuição log-normal). |
| `poupanca` | `float` | `>= 0.0` | Reserva financeira para custear abrigo privado ou mudança para o morro. |
| `nivel_de_medo` | `float` | `[0.0, 1.0]` | Percepção de risco e urgência. |
| `ceticismo` | `float` | `[0.0, 1.0]` | Descrença no tsunami (`crenca = 1 - ceticismo`). |
| `localizacao` | `Localizacao` | `praia`, `abrigo_privado`, `alto_do_morro`, `torre` | Posição espacial antes e após a evacuação final. |
| `investiu_preparacao` | `bool` | `True / False` | Indica se o agente financiou preparação privada. |
| `ano_preparacao` | `int \| None` | `1 .. 50` ou `None` | Ano da primeira ação de preparação privada. |
| `sobreviveu` | `bool \| None` | `True / False / None` | Preenchido após `executar_tsunami()`. |
| `vizinhos` | `list[HabitanteAgent]` | Lista de tamanho `k` | Rede social usada para influência entre pares. |

### 3. Variáveis Globais do Modelo (`CidadeTsunamiModel`)

- `ano_atual` (`int`): contador anual (`0` a `50`).
- `fundo_municipal` (`float`): saldo acumulado de impostos municipais disponível para obras.
- `num_torres` (`int`) e `capacidade_por_torre` (`int = 60`): torres públicas de evacuação vertical.
- `nivel_muro` (`float`, `0.0` a `1.0`): cobertura de muros oceânicos construídos em módulos de `10%`.
- `nivel_boatos` (`float`, `0.05` a `0.95`): variável global de boatos; cresce em anos calmos ou sob discursos negacionistas e cai após eventos climáticos reais.
- `discurso_prefeito` (`int`): `+1` (pró-prevenção), `0` (neutro) ou `-1` (minimizador), atualizado em ciclos eleitorais de 4 anos.
- `evento_climatico_atual` (`bool`): indica se houve evento costeiro no ano corrente.

### 4. Séries do `DataCollector` e Resultado Final (`ResultadoTsunami`)

- **Séries anuais (`obter_dataframe_modelo()`)**: `Ano`, `Praia`, `Abrigo_Privado`, `Alto_do_Morro`, `Preparados_Total`, `Medo_Medio`, `Ceticismo_Medio`, `Crenca_Media`, `Nivel_Boatos`, `Discurso_Prefeito`, `Evento_Climatico`, `Fundo_Municipal`, `Num_Torres`, `Capacidade_Torres`, `Nivel_Muro`.
- **Resultado do tsunami (`ResultadoTsunami`)**: `total_habitantes`, `total_sobreviventes`, `total_vitimas`, `taxa_sobrevivencia`, `por_localizacao` (detalhamento para `alto_do_morro`, `torre`, `abrigo_privado` e `praia`), `torres_construidas`, `capacidade_torres`, `vagas_ocupadas_torres` e `nivel_muro`.

---

## Como Executar

```powershell
# 1. Ativar o ambiente virtual (ou usar o caminho direto de .venv\Scripts)
cd simulador-tsunami

# 2. Instalar dependências (caso ainda não estejam instaladas)
.\.venv\Scripts\python.exe -m pip install -r requirements.txt

# 3. Iniciar o painel interativo Streamlit
.\.venv\Scripts\streamlit.exe run app.py

# 4. Rodar os testes e conferir a execução das asserções essenciais
.\.venv\Scripts\python.exe -B -X utf8 verificar_testes.py modelo
.\.venv\Scripts\python.exe -B -X utf8 verificar_testes.py propriedades

# 5. Verificar se o teste detecta a troca de coluna no relatório
.\.venv\Scripts\python.exe -B -X utf8 verificar_mutacao.py
```

## Como conferir o relatório

O verificador cruza os casos aprovados pelo pytest com os que executaram pelo menos uma asserção. Casos obrigatórios ausentes, pulados ou vazios reprovam a checagem. Ao renomear um teste ou um cenário essencial, atualize também os identificadores em `verificar_testes.py`. Essa conferência mede a execução. Para aferir se as asserções detectam um erro específico, use a contraprova.

O teste de propriedades compara os totais de cada local com os registros individuais, confere as somas globais e calcula a ocupação das torres a partir da demanda anterior à evacuação. As quatro sementes cobrem o cenário padrão, ausência de torres, lotação e vagas livres.

A contraprova repete o cenário padrão em duas cópias temporárias. Na segunda, a árvore sintática identifica onde copiar o número de vítimas para a coluna de sobreviventes. O comando só passa quando o original está correto e o teste acusa a soma incoerente na cópia alterada. A fábrica pode separar as duas execuções com `FABRICA_CONTRAPROVA=0` para o original e `FABRICA_CONTRAPROVA=1` para a variante. Nesse segundo modo, a detecção esperada retorna código 1 e a mensagem `Totais por local inconsistentes` no fluxo de erro.
