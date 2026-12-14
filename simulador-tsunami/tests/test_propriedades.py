"""Conciliação do relatório do painel com a população e a ocupação das torres."""

from dataclasses import replace
from pathlib import Path
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from model import CidadeTsunamiModel, Localizacao, ParametrosSimulacao


CIDADE_PEQUENA = ParametrosSimulacao(
    num_habitantes=200, horizonte_anos=10, custo_obras=0.4, taxa_imposto_municipal=0.15,
)


@pytest.mark.parametrize("parametros", [
    pytest.param(ParametrosSimulacao(seed=42), id="padrao"),
    pytest.param(replace(CIDADE_PEQUENA, seed=11, taxa_imposto_municipal=0), id="sem-torres"),
    pytest.param(replace(CIDADE_PEQUENA, seed=33), id="torres-lotadas"),
    pytest.param(replace(CIDADE_PEQUENA, seed=22, taxa_crenca_inicial=1.0,
                         frequencia_eventos_climaticos=0.6, prob_discurso_pro_prevencao=1.0),
                 id="vagas-livres"),
])
def test_totais_por_localizacao(parametros: ParametrosSimulacao) -> None:
    modelo = CidadeTsunamiModel(parametros)
    resultado = modelo.executar_simulacao_completa()
    locais = resultado.por_localizacao
    pessoas = modelo.obter_dataframe_agentes()
    assert len(pessoas) == pessoas["id"].nunique() == parametros.num_habitantes
    assert pessoas["sobreviveu"].notna().all()
    assert set(locais) == set(Localizacao)

    for local, linha in locais.items():
        total = linha["total"]
        vivos = linha["sobreviventes"]
        vitimas = linha["vitimas"]
        assert vivos + vitimas == total, (
            f"Total incoerente em {local} (semente {parametros.seed}) · "
            f"{vivos} sobreviventes + {vitimas} vítimas para {total} habitantes"
        )
        grupo = pessoas.loc[pessoas["localizacao"] == local, "sobreviveu"]
        assert total == len(grupo)
        assert vivos == grupo.sum()
        assert vitimas == (~grupo).sum()
        assert linha["taxa_sobrevivencia"] == pytest.approx(vivos / total if total else 0.0)

    assert sum(d["total"] for d in locais.values()) == resultado.total_habitantes == len(pessoas)
    assert sum(d["sobreviventes"] for d in locais.values()) == resultado.total_sobreviventes
    assert sum(d["vitimas"] for d in locais.values()) == resultado.total_vitimas
    assert resultado.taxa_sobrevivencia == pytest.approx(pessoas["sobreviveu"].mean())

    # A série anual registra a população da praia antes da evacuação final.
    demanda = modelo.obter_dataframe_modelo()["Praia"].iloc[-1]
    vagas = resultado.capacidade_torres
    assert vagas == resultado.torres_construidas * modelo.capacidade_por_torre
    assert resultado.vagas_ocupadas_torres == locais[Localizacao.TORRE]["total"] == min(vagas, demanda)
    assert locais[Localizacao.PRAIA]["total"] == demanda - resultado.vagas_ocupadas_torres
