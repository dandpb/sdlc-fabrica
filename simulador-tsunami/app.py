"""
Painel de Controle Interativo (Streamlit) para o Simulador ABM: Cidade vs. Tsunami.

Permite ajustar em tempo real os parâmetros principais (custo das obras,
taxa inicial de crença e frequência de eventos climáticos), além de parâmetros
avançados (impostos, boatos, perfil político, população e semente aleatória),
visualizando a evolução temporal e o impacto do tsunami ao final do horizonte.
"""

from __future__ import annotations

from typing import Any

import altair as alt
import numpy as np
import pandas as pd
import streamlit as st

from model import (
    CidadeTsunamiModel,
    ParametrosSimulacao,
    ROTULOS_LOCALIZACAO,
)

st.set_page_config(
    page_title="Simulador ABM: Cidade vs. Tsunami (50 Anos)",
    page_icon="🌊",
    layout="wide",
)


@st.cache_data(show_spinner=False)
def executar_simulacao_em_cache(
    num_habitantes: int,
    horizonte_anos: int,
    custo_obras: float,
    taxa_crenca_inicial: float,
    frequencia_eventos_climaticos: float,
    taxa_imposto_municipal: float,
    nivel_boatos_inicial: float,
    prob_discurso_pro_prevencao: float,
    seed: int,
) -> tuple[pd.DataFrame, pd.DataFrame, dict[str, Any]]:
    """Executa a simulação completa e armazena os DataFrames em cache para resposta rápida."""
    params = ParametrosSimulacao(
        num_habitantes=num_habitantes,
        horizonte_anos=horizonte_anos,
        custo_obras=custo_obras,
        taxa_crenca_inicial=taxa_crenca_inicial,
        frequencia_eventos_climaticos=frequencia_eventos_climaticos,
        taxa_imposto_municipal=taxa_imposto_municipal,
        nivel_boatos_inicial=nivel_boatos_inicial,
        prob_discurso_pro_prevencao=prob_discurso_pro_prevencao,
        seed=seed,
    )
    modelo = CidadeTsunamiModel(params)
    resultado = modelo.executar_simulacao_completa()
    df_modelo = modelo.obter_dataframe_modelo()
    df_agentes = modelo.obter_dataframe_agentes()
    return df_modelo, df_agentes, resultado.to_dict()


def _construir_grafico_localizacao(df_modelo: pd.DataFrame) -> alt.Chart:
    """Cria gráfico de área empilhada da população por localização ao longo dos anos."""
    df_long = df_modelo.melt(
        id_vars=["Ano"],
        value_vars=["Alto_do_Morro", "Abrigo_Privado", "Praia"],
        var_name="Localizacao",
        value_name="Habitantes",
    )
    mapa_nomes = {
        "Alto_do_Morro": "Alto do Morro",
        "Abrigo_Privado": "Abrigo Privado",
        "Praia": "Praia (Zona de Risco)",
    }
    df_long["Localizacao"] = df_long["Localizacao"].map(mapa_nomes)

    area = (
        alt.Chart(df_long)
        .mark_area(opacity=0.85)
        .encode(
            x=alt.X("Ano:Q", title="Ano da Simulação"),
            y=alt.Y("Habitantes:Q", stack="zero", title="Número de Habitantes"),
            color=alt.Color(
                "Localizacao:N",
                title="Localização",
                scale=alt.Scale(
                    domain=["Alto do Morro", "Abrigo Privado", "Praia (Zona de Risco)"],
                    range=["#1b9e77", "#386cb0", "#e78ac3"],
                ),
            ),
            tooltip=["Ano:Q", "Localizacao:N", "Habitantes:Q"],
        )
    )

    df_eventos = df_modelo[df_modelo["Evento_Climatico"] == 1][["Ano"]].copy()
    if df_eventos.empty:
        return area.properties(height=320, title="Distribuição da População ao Longo dos Anos")

    regras = (
        alt.Chart(df_eventos)
        .mark_rule(color="#d95f02", strokeDash=[4, 4], opacity=0.65)
        .encode(
            x="Ano:Q",
            tooltip=[alt.Tooltip("Ano:Q", title="Evento Climático no Ano")],
        )
    )
    return (area + regras).properties(
        height=320,
        title="Distribuição da População por Localização (linhas tracejadas = eventos climáticos)",
    )


def _construir_grafico_psicologia(df_modelo: pd.DataFrame) -> alt.Chart:
    """Cria gráfico de linhas para medo médio, ceticismo, crença e boatos."""
    df_long = df_modelo.melt(
        id_vars=["Ano"],
        value_vars=["Crenca_Media", "Medo_Medio", "Ceticismo_Medio", "Nivel_Boatos"],
        var_name="Indicador",
        value_name="Valor",
    )
    mapa = {
        "Crenca_Media": "Crença Média",
        "Medo_Medio": "Medo Médio",
        "Ceticismo_Medio": "Ceticismo Médio",
        "Nivel_Boatos": "Nível de Boatos",
    }
    df_long["Indicador"] = df_long["Indicador"].map(mapa)

    return (
        alt.Chart(df_long)
        .mark_line(strokeWidth=2.5)
        .encode(
            x=alt.X("Ano:Q", title="Ano da Simulação"),
            y=alt.Y("Valor:Q", title="Índice (0 a 1)", scale=alt.Scale(domain=[0, 1])),
            color=alt.Color(
                "Indicador:N",
                title="Indicador",
                scale=alt.Scale(
                    domain=["Crença Média", "Medo Médio", "Ceticismo Médio", "Nível de Boatos"],
                    range=["#1b9e77", "#e6ab02", "#7570b3", "#e7298a"],
                ),
            ),
            tooltip=["Ano:Q", "Indicador:N", alt.Tooltip("Valor:Q", format=".2f")],
        )
        .properties(height=320, title="Dinâmica Psicológica Coletiva e Boatos")
    )


def _construir_grafico_infraestrutura(df_modelo: pd.DataFrame) -> alt.Chart:
    """Cria gráfico da evolução da capacidade das torres e do percentual de muro construído."""
    df_infra = df_modelo[["Ano", "Capacidade_Torres", "Nivel_Muro", "Fundo_Municipal"]].copy()
    df_infra["Nivel_Muro_Pct"] = df_infra["Nivel_Muro"] * 100.0

    base = alt.Chart(df_infra).encode(x=alt.X("Ano:Q", title="Ano da Simulação"))
    linha_torres = base.mark_line(color="#2b8cbe", strokeWidth=2.5).encode(
        y=alt.Y("Capacidade_Torres:Q", title="Capacidade das Torres (vagas)"),
        tooltip=["Ano:Q", "Capacidade_Torres:Q", alt.Tooltip("Fundo_Municipal:Q", format=",.1f")],
    )
    linha_muro = base.mark_line(color="#e6550d", strokeWidth=2.5, strokeDash=[5, 3]).encode(
        y=alt.Y("Nivel_Muro_Pct:Q", title="Nível dos Muros (%)", scale=alt.Scale(domain=[0, 100])),
        tooltip=["Ano:Q", alt.Tooltip("Nivel_Muro_Pct:Q", title="Muros (%)", format=".0f")],
    )
    return (
        alt.layer(linha_torres, linha_muro)
        .resolve_scale(y="independent")
        .properties(
            height=300,
            title="Infraestrutura Municipal: Vagas em Torres (azul) vs. Muros de Contenção % (laranja)",
        )
    )


def _construir_grafico_impacto_local(resultado: dict[str, Any]) -> alt.Chart:
    """Cria gráfico de barras agrupadas com sobreviventes e vítimas por localização final."""
    linhas = []
    for loc_dados in resultado["por_localizacao"].values():
        linhas.append(
            {
                "Localizacao": loc_dados["rotulo"],
                "Desfecho": "Sobreviventes",
                "Quantidade": loc_dados["sobreviventes"],
            }
        )
        linhas.append(
            {
                "Localizacao": loc_dados["rotulo"],
                "Desfecho": "Vítimas",
                "Quantidade": loc_dados["vitimas"],
            }
        )
    df_imp = pd.DataFrame(linhas)
    ordem = [
        ROTULOS_LOCALIZACAO["alto_do_morro"],
        ROTULOS_LOCALIZACAO["torre"],
        ROTULOS_LOCALIZACAO["abrigo_privado"],
        ROTULOS_LOCALIZACAO["praia"],
    ]

    return (
        alt.Chart(df_imp)
        .mark_bar()
        .encode(
            x=alt.X("Localizacao:N", sort=ordem, title="Localização Final no Tsunami"),
            y=alt.Y("Quantidade:Q", title="Habitantes"),
            xOffset="Desfecho:N",
            color=alt.Color(
                "Desfecho:N",
                scale=alt.Scale(domain=["Sobreviventes", "Vítimas"], range=["#1b9e77", "#d95f02"]),
            ),
            tooltip=["Localizacao:N", "Desfecho:N", "Quantidade:Q"],
        )
        .properties(height=340, title="Sobreviventes vs. Vítimas por Localização Final")
    )


def _construir_grafico_desigualdade_renda(df_agentes: pd.DataFrame) -> alt.Chart:
    """Analisa a taxa de sobrevivência por quartil de renda para evidenciar desigualdade emergente."""
    df_tmp = df_agentes.copy()
    try:
        df_tmp["Quartil_Renda"] = pd.qcut(
            df_tmp["renda"],
            q=4,
            labels=["1º Quartil (Menor Renda)", "2º Quartil", "3º Quartil", "4º Quartil (Maior Renda)"],
        )
    except ValueError:
        df_tmp["Quartil_Renda"] = "Faixa Única"

    resumo = (
        df_tmp.groupby("Quartil_Renda", observed=False)["sobreviveu"]
        .agg(["mean", "count"])
        .reset_index()
    )
    resumo["Taxa_Sobrevivencia_Pct"] = resumo["mean"] * 100.0

    return (
        alt.Chart(resumo)
        .mark_bar(color="#386cb0")
        .encode(
            x=alt.X("Quartil_Renda:N", title="Quartil de Renda Anual"),
            y=alt.Y(
                "Taxa_Sobrevivencia_Pct:Q",
                title="Taxa de Sobrevivência (%)",
                scale=alt.Scale(domain=[0, 100]),
            ),
            tooltip=[
                "Quartil_Renda:N",
                alt.Tooltip("Taxa_Sobrevivencia_Pct:Q", title="Sobrevivência (%)", format=".1f"),
                alt.Tooltip("count:Q", title="Habitantes"),
            ],
        )
        .properties(height=320, title="Sobrevivência por Faixa de Renda (Efeito Socioeconômico Emergente)")
    )


def main() -> None:
    """Renderiza o painel completo do Simulador ABM no Streamlit."""
    if "seed_simulacao" not in st.session_state:
        st.session_state["seed_simulacao"] = 42

    with st.sidebar:
        st.header("Painel de Controle")
        st.caption("Ajuste os parâmetros em tempo real para testar cenários.")

        custo_obras = st.slider(
            "Custo das obras (multiplicador)",
            min_value=0.4,
            max_value=3.0,
            value=1.0,
            step=0.1,
            help="Multiplica o custo de abrigos privados, mudança para o morro, torres de fuga e muros.",
        )
        taxa_crenca_pct = st.slider(
            "Taxa inicial de crença (%)",
            min_value=0,
            max_value=100,
            value=45,
            step=5,
            help="Define a crença média inicial da população no alerta (ceticismo inicial = 1 - crença).",
        )
        freq_clima_pct = st.slider(
            "Frequência anual de eventos climáticos (%)",
            min_value=0,
            max_value=60,
            value=18,
            step=2,
            help="Probabilidade anual de ocorrer um evento costeiro extremo que reforça o alerta.",
        )

        with st.expander("Parâmetros Avançados", expanded=False):
            num_habitantes = st.slider("Número de habitantes", 200, 2000, 1000, step=100)
            horizonte_anos = st.slider("Horizonte da simulação (anos)", 10, 100, 50, step=5)
            imposto_pct = st.slider("Imposto municipal para infraestrutura (%)", 0, 15, 5, step=1)
            boatos_pct = st.slider("Nível inicial de boatos (%)", 0, 90, 30, step=5)
            discurso_pct = st.slider(
                "Tendência de discursos pró-prevenção (%)", 0, 100, 55, step=5
            )
            col_seed, col_btn = st.columns([2, 1])
            with col_seed:
                seed_input = st.number_input(
                    "Semente (seed)",
                    min_value=0,
                    max_value=999999,
                    value=int(st.session_state["seed_simulacao"]),
                    step=1,
                )
                st.session_state["seed_simulacao"] = int(seed_input)
            with col_btn:
                st.write("")
                if st.button("Sortear"):
                    st.session_state["seed_simulacao"] = int(np.random.default_rng().integers(1, 99999))
                    st.rerun()

    df_modelo, df_agentes, resultado = executar_simulacao_em_cache(
        num_habitantes=num_habitantes,
        horizonte_anos=horizonte_anos,
        custo_obras=float(custo_obras),
        taxa_crenca_inicial=taxa_crenca_pct / 100.0,
        frequencia_eventos_climaticos=freq_clima_pct / 100.0,
        taxa_imposto_municipal=imposto_pct / 100.0,
        nivel_boatos_inicial=boatos_pct / 100.0,
        prob_discurso_pro_prevencao=discurso_pct / 100.0,
        seed=int(st.session_state["seed_simulacao"]),
    )

    st.title("Simulador ABM: Cidade Costeira vs. Tsunami Previsível")
    st.markdown(
        f"Simulação baseada em agentes (**Mesa 3**) com **{num_habitantes:,} habitantes** "
        f"ao longo de **{horizonte_anos} anos** de preparação antes da chegada do tsunami."
    )

    # Linha de KPIs principais
    ceticismo_final = float(df_modelo["Ceticismo_Medio"].iloc[-1])
    k1, k2, k3, k4, k5 = st.columns(5)
    k1.metric("Taxa de Sobrevivência", f"{resultado['taxa_sobrevivencia']:.1%}")
    k2.metric(
        "Sobreviventes",
        f"{resultado['total_sobreviventes']:,} / {resultado['total_habitantes']:,}",
    )
    k3.metric(
        "Torres de Fuga",
        f"{resultado['torres_construidas']} ({resultado['capacidade_torres']} vagas)",
    )
    k4.metric("Nível dos Muros", f"{resultado['nivel_muro']:.0%}")
    k5.metric("Ceticismo Final Médio", f"{ceticismo_final:.1%}")

    aba_evolucao, aba_impacto, aba_agentes, aba_estrutura = st.tabs(
        [
            "Evolução dos 50 Anos",
            "Impacto do Tsunami",
            "Dados dos Agentes & Exportação",
            "Estrutura de Dados & Regras",
        ]
    )

    with aba_evolucao:
        col_g1, col_g2 = st.columns(2)
        with col_g1:
            st.altair_chart(_construir_grafico_localizacao(df_modelo), width="stretch")
        with col_g2:
            st.altair_chart(_construir_grafico_psicologia(df_modelo), width="stretch")

        st.altair_chart(_construir_grafico_infraestrutura(df_modelo), width="stretch")

    with aba_impacto:
        col_i1, col_i2 = st.columns(2)
        with col_i1:
            st.altair_chart(_construir_grafico_impacto_local(resultado), width="stretch")
        with col_i2:
            st.altair_chart(_construir_grafico_desigualdade_renda(df_agentes), width="stretch")

        st.subheader("Detalhamento por Localização Final")
        linhas_tabela = []
        for dados in resultado["por_localizacao"].values():
            linhas_tabela.append(
                {
                    "Localização Final": dados["rotulo"],
                    "Total de Habitantes": dados["total"],
                    "Sobreviventes": dados["sobreviventes"],
                    "Vítimas": dados["vitimas"],
                    "Taxa de Sobrevivência": f"{dados['taxa_sobrevivencia']:.1%}",
                }
            )
        st.dataframe(pd.DataFrame(linhas_tabela), width="stretch", hide_index=True)

    with aba_agentes:
        st.subheader("Inspeção Individual dos Habitantes no Ano Final")
        col_f1, col_f2 = st.columns(2)
        with col_f1:
            locais_disponiveis = sorted(df_agentes["localizacao_rotulo"].unique().tolist())
            filtro_loc = st.multiselect(
                "Filtrar por localização final",
                options=locais_disponiveis,
                default=locais_disponiveis,
            )
        with col_f2:
            filtro_sobrev = st.selectbox(
                "Filtrar por desfecho no tsunami",
                options=["Todos", "Apenas Sobreviventes", "Apenas Vítimas"],
            )

        df_filtrado = df_agentes[df_agentes["localizacao_rotulo"].isin(filtro_loc)]
        if filtro_sobrev == "Apenas Sobreviventes":
            df_filtrado = df_filtrado[df_filtrado["sobreviveu"] == True]  # noqa: E712
        elif filtro_sobrev == "Apenas Vítimas":
            df_filtrado = df_filtrado[df_filtrado["sobreviveu"] == False]  # noqa: E712

        st.dataframe(df_filtrado, width="stretch", hide_index=True)

        col_dl1, col_dl2 = st.columns(2)
        with col_dl1:
            st.download_button(
                "Baixar série anual (CSV)",
                data=df_modelo.to_csv(index=False).encode("utf-8"),
                file_name="evolucao_anual.csv",
                mime="text/csv",
            )
        with col_dl2:
            st.download_button(
                "Baixar dados dos agentes (CSV)",
                data=df_agentes.to_csv(index=False).encode("utf-8"),
                file_name="agentes_ano_final.csv",
                mime="text/csv",
            )

    with aba_estrutura:
        st.subheader("Estrutura de Dados e Regras da Simulação")
        st.markdown(
            """
**1. Atributos do Agente (`HabitanteAgent`)**
- `idade` (`int`): idade em anos (18–75 iniciais; sucessão geracional após os 85 anos mantendo a população fixa).
- `renda` (`float`): renda anual em milhares de R$ (distribuição log-normal entre 15 e 350).
- `poupanca` (`float`): reserva acumulada para investir em preparação privada.
- `nivel_de_medo` (`float`, 0–1): percepção de urgência e risco.
- `ceticismo` (`float`, 0–1): descrença quanto ao tsunami (`crenca = 1 - ceticismo`).
- `localizacao` (`str`): `"praia"`, `"abrigo_privado"`, `"alto_do_morro"` ou `"torre"`.
- `vizinhos` (`list`): rede social local com 8 habitantes para influência entre pares.

**2. Variáveis Globais do Modelo (`CidadeTsunamiModel`)**
- `taxa_imposto_municipal`: alíquota anual sobre a renda destinada ao `fundo_municipal`.
- `num_torres` e `nivel_muro`: infraestrutura financiada pelos impostos conforme o ciclo político (`discurso_prefeito`: `+1`, `0`, `-1`).
- `nivel_boatos`: variável global de desinformação que eleva o ceticismo em anos calmos ou sob discursos negacionistas.
- `evento_climatico_atual`: sorteado anualmente segundo `frequencia_eventos_climaticos`; reduz boatos e ceticismo e eleva o medo.

**3. Regras de Decisão e Sobrevivência no Tsunami**
- A cada ano, o agente pondera `nivel_de_medo`, `crenca`, preparação dos `vizinhos` e urgência temporal. Ao cruzar o limiar de propensão (`>= 0.556`), investe em `alto_do_morro` ou `abrigo_privado` se tiver `poupanca` suficiente (custos escalados por `custo_obras`).
- No ano final, habitantes ainda na `praia` tentam evacuar para as `torres` disponíveis (60 vagas por torre). A probabilidade de sobrevivência depende da localização final e da proteção dos muros (`alto_do_morro`: 98%; `torre`: 90%–95%; `abrigo_privado`: 62%–88%; `praia`: 8%–35%).
"""
        )


if __name__ == "__main__":
    main()
