"""Testes automatizados do modelo ABM e do painel Streamlit."""

from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
from streamlit.testing.v1 import AppTest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from model import CidadeTsunamiModel, Localizacao, ParametrosSimulacao


def test_simulacao_padrao_invariantes() -> None:
    """Verifica invariantes básicos com 1.000 habitantes durante 50 anos."""
    modelo = CidadeTsunamiModel(ParametrosSimulacao(seed=42))
    resultado = modelo.executar_simulacao_completa()
    df_modelo = modelo.obter_dataframe_modelo()
    df_agentes = modelo.obter_dataframe_agentes()

    assert len(modelo.agents) == 1000
    assert modelo.ano_atual == 50
    assert modelo.tsunami_executado is True
    assert len(df_modelo) == 51  # Ano 0 até Ano 50
    assert len(df_agentes) == 1000

    assert resultado.total_habitantes == 1000
    assert resultado.total_sobreviventes + resultado.total_vitimas == 1000
    assert 0.0 <= resultado.taxa_sobrevivencia <= 1.0

    # Todos os atributos limitados permanecem em [0, 1]
    assert (df_agentes["nivel_de_medo"] >= 0.0).all()
    assert (df_agentes["nivel_de_medo"] <= 1.0).all()
    assert (df_agentes["ceticismo"] >= 0.0).all()
    assert (df_agentes["ceticismo"] <= 1.0).all()

    locais_validos = {loc.value for loc in Localizacao}
    assert set(df_agentes["localizacao"].unique()).issubset(locais_validos)
    assert df_agentes["sobreviveu"].notna().all()


def test_reprodutibilidade_seed() -> None:
    """Duas execuções com a mesma seed devem produzir resultados idênticos."""
    m1 = CidadeTsunamiModel(ParametrosSimulacao(seed=123))
    r1 = m1.executar_simulacao_completa()

    m2 = CidadeTsunamiModel(ParametrosSimulacao(seed=123))
    r2 = m2.executar_simulacao_completa()

    assert r1.total_sobreviventes == r2.total_sobreviventes
    assert r1.torres_construidas == r2.torres_construidas
    assert r1.nivel_muro == r2.nivel_muro
    assert m1.obter_dataframe_modelo().equals(m2.obter_dataframe_modelo())
    assert m1.obter_dataframe_agentes().equals(m2.obter_dataframe_agentes())


def test_sensibilidade_crenca_inicial() -> None:
    """Maior crença inicial deve gerar mais preparação privada e maior sobrevivência."""
    sobrev_alta, prep_alta = [], []
    sobrev_baixa, prep_baixa = [], []

    for seed in (11, 22, 33):
        m_alta = CidadeTsunamiModel(ParametrosSimulacao(taxa_crenca_inicial=0.85, seed=seed))
        r_alta = m_alta.executar_simulacao_completa()
        sobrev_alta.append(r_alta.taxa_sobrevivencia)
        prep_alta.append(int(m_alta.obter_dataframe_modelo()["Preparados_Total"].iloc[-1]))

        m_baixa = CidadeTsunamiModel(ParametrosSimulacao(taxa_crenca_inicial=0.10, seed=seed))
        r_baixa = m_baixa.executar_simulacao_completa()
        sobrev_baixa.append(r_baixa.taxa_sobrevivencia)
        prep_baixa.append(int(m_baixa.obter_dataframe_modelo()["Preparados_Total"].iloc[-1]))

    assert np.mean(prep_alta) > np.mean(prep_baixa)
    assert np.mean(sobrev_alta) > np.mean(sobrev_baixa)


def test_sensibilidade_custo_obras() -> None:
    """Custo menor de obras deve permitir mais infraestrutura/preparação e maior sobrevivência."""
    m_barato = CidadeTsunamiModel(ParametrosSimulacao(custo_obras=0.5, seed=42))
    r_barato = m_barato.executar_simulacao_completa()
    prep_barato = int(m_barato.obter_dataframe_modelo()["Preparados_Total"].iloc[-1])

    m_caro = CidadeTsunamiModel(ParametrosSimulacao(custo_obras=2.5, seed=42))
    r_caro = m_caro.executar_simulacao_completa()
    prep_caro = int(m_caro.obter_dataframe_modelo()["Preparados_Total"].iloc[-1])

    assert prep_barato > prep_caro
    assert (r_barato.torres_construidas + r_barato.nivel_muro) > (
        r_caro.torres_construidas + r_caro.nivel_muro
    )
    assert r_barato.taxa_sobrevivencia > r_caro.taxa_sobrevivencia


def test_sensibilidade_eventos_climaticos() -> None:
    """Maior frequência de eventos climáticos deve reduzir o ceticismo final e ampliar a preparação."""
    m_freq = CidadeTsunamiModel(
        ParametrosSimulacao(frequencia_eventos_climaticos=0.50, seed=42)
    )
    m_freq.executar_simulacao_completa()
    df_freq = m_freq.obter_dataframe_modelo()

    m_zero = CidadeTsunamiModel(
        ParametrosSimulacao(frequencia_eventos_climaticos=0.0, seed=42)
    )
    m_zero.executar_simulacao_completa()
    df_zero = m_zero.obter_dataframe_modelo()

    assert df_freq["Ceticismo_Medio"].iloc[-1] < df_zero["Ceticismo_Medio"].iloc[-1]
    assert df_freq["Preparados_Total"].iloc[-1] > df_zero["Preparados_Total"].iloc[-1]


def test_app_streamlit_renderiza() -> None:
    """Garante que o painel Streamlit carrega e executa sem exceções."""
    app_path = Path(__file__).resolve().parents[1] / "app.py"
    at = AppTest.from_file(str(app_path))
    at.run(timeout=30)
    assert not at.exception
    assert len(at.metric) == 5
