"""
Simulação Baseada em Agentes (ABM) de uma Cidade Costeira diante de um Tsunami Previsível.

Implementado com **Mesa 3** (`mesa.Model`, `mesa.Agent`, `mesa.DataCollector`) para simular
1.000 habitantes durante 50 anos após o aviso de um tsunami futuro, considerando:
- Atributos individuais: idade, renda, poupança, nível de medo, ceticismo e rede social.
- Dinâmica anual: influência social entre vizinhos, discursos do prefeito, eventos climáticos
  aleatórios, propagação de boatos, arrecadação de impostos e obras públicas (torres de fuga e muros).
- Evento final de tsunami no ano 50: evacuação para torres disponíveis e cálculo da taxa
  de sobrevivência conforme a localização final (praia, abrigo privado, torre ou alto do morro).
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
from enum import StrEnum
from typing import Any

import mesa
import numpy as np
import pandas as pd


class Localizacao(StrEnum):
    """Localizações possíveis de um habitante ao longo da simulação e no tsunami."""

    PRAIA = "praia"
    ABRIGO_PRIVADO = "abrigo_privado"
    ALTO_DO_MORRO = "alto_do_morro"
    TORRE = "torre"


ROTULOS_LOCALIZACAO: dict[str, str] = {
    Localizacao.ALTO_DO_MORRO: "Alto do Morro",
    Localizacao.TORRE: "Torre de Fuga",
    Localizacao.ABRIGO_PRIVADO: "Abrigo Privado",
    Localizacao.PRAIA: "Praia (Zona de Risco)",
}

# Custos-base em milhares de R$ (escalados pelo multiplicador global `custo_obras`)
CUSTO_BASE_ABRIGO_PRIVADO: float = 65.0
CUSTO_BASE_MUDANCA_MORRO: float = 160.0
CUSTO_BASE_TORRE_PUBLICA: float = 9000.0
CUSTO_BASE_MODULO_MURO: float = 7500.0

CAPACIDADE_PADRAO_TORRE: int = 60
INCREMENTO_MODULO_MURO: float = 0.10


def _limitar(valor: float, minimo: float = 0.0, maximo: float = 1.0) -> float:
    """Restringe um número em ponto flutuante ao intervalo fechado [minimo, maximo]."""
    if valor < minimo:
        return minimo
    if valor > maximo:
        return maximo
    return float(valor)


@dataclass(frozen=True)
class ParametrosSimulacao:
    """Estrutura de entrada com os hiperparâmetros globais da simulação ABM."""

    num_habitantes: int = 1000
    horizonte_anos: int = 50
    custo_obras: float = 1.0
    taxa_crenca_inicial: float = 0.45
    frequencia_eventos_climaticos: float = 0.18
    taxa_imposto_municipal: float = 0.05
    nivel_boatos_inicial: float = 0.30
    prob_discurso_pro_prevencao: float = 0.55
    num_vizinhos_sociais: int = 8
    coletar_historico_agentes: bool = False
    seed: int | None = 42


@dataclass
class ResultadoTsunami:
    """Estrutura de saída consolidada após o impacto do tsunami no ano final."""

    total_habitantes: int
    total_sobreviventes: int
    total_vitimas: int
    taxa_sobrevivencia: float
    por_localizacao: dict[str, dict[str, float | int]]
    torres_construidas: int
    capacidade_torres: int
    vagas_ocupadas_torres: int
    nivel_muro: float

    def to_dict(self) -> dict[str, Any]:
        """Converte o resultado para dicionário serializável (útil para cache no Streamlit)."""
        return asdict(self)


class HabitanteAgent(mesa.Agent):
    """
    Agente que representa um habitante da cidade costeira.

    Atributos principais exigidos:
    - `idade`: idade em anos (com sucessão geracional se ultrapassar 85 anos).
    - `renda`: renda anual em milhares de R$.
    - `nivel_de_medo`: percepção emocional de risco no intervalo [0, 1].
    - `ceticismo`: descrença quanto à gravidade/ocorrência do tsunami no intervalo [0, 1].
    """

    def __init__(
        self,
        model: "CidadeTsunamiModel",
        idade: int,
        renda: float,
        nivel_de_medo: float,
        ceticismo: float,
    ) -> None:
        super().__init__(model)
        self.idade: int = idade
        self.renda: float = float(renda)
        self.nivel_de_medo: float = _limitar(nivel_de_medo)
        self.ceticismo: float = _limitar(ceticismo)
        self.ceticismo_inicial: float = self.ceticismo

        # Reserva financeira inicial proporcional à renda anual
        self.poupanca: float = self.renda * float(model.rng.uniform(0.15, 0.45))

        # Estado espacial e de preparação
        self.localizacao: str = Localizacao.PRAIA
        self.investiu_preparacao: bool = False
        self.ano_preparacao: int | None = None
        self.sobreviveu: bool | None = None

        # Rede de contatos locais (conectada após a criação de todos os agentes)
        self.vizinhos: list[HabitanteAgent] = []

    @property
    def crenca(self) -> float:
        """Grau de crença no alerta do tsunami (complemento do ceticismo)."""
        return 1.0 - self.ceticismo

    def step(self) -> None:
        """Executa um ciclo anual de vida, finanças, psicologia e decisão do habitante."""
        self._atualizar_ciclo_de_vida()
        self._processar_financas_e_impostos()
        fracao_vizinhos_preparados = self._atualizar_estado_psicologico()
        self._decidir_preparacao(fracao_vizinhos_preparados)

    def _atualizar_ciclo_de_vida(self) -> None:
        """Envelhece o habitante e simula sucessão familiar para manter a população estável."""
        self.idade += 1
        if self.idade <= 85:
            return

        # Sucessão geracional: um herdeiro jovem assume o domicílio na mesma localização
        rng = self.model.rng
        self.idade = int(rng.integers(22, 36))
        self.poupanca *= 0.50
        fator_renda = float(rng.uniform(0.75, 1.30))
        self.renda = float(np.clip(self.renda * fator_renda, 15.0, 350.0))

        # O herdeiro herda parcialmente a visão da família, suavizada pela vizinhança
        if self.vizinhos:
            medo_viz = float(np.mean([v.nivel_de_medo for v in self.vizinhos]))
            cet_viz = float(np.mean([v.ceticismo for v in self.vizinhos]))
            self.nivel_de_medo = _limitar(0.5 * self.nivel_de_medo + 0.5 * medo_viz)
            self.ceticismo = _limitar(0.5 * self.ceticismo + 0.5 * cet_viz)

    def _processar_financas_e_impostos(self) -> None:
        """Recolhe imposto municipal e acumula poupança conforme o engajamento preventivo."""
        imposto = self.renda * self.model.taxa_imposto_municipal
        self.model.arrecadacao_anual += imposto

        renda_liquida = self.renda - imposto
        # Quem sente mais medo e acredita no alerta poupa uma parcela maior para se proteger
        motivacao_poupanca = self.nivel_de_medo * self.crenca
        taxa_poupanca = 0.02 + 0.12 * motivacao_poupanca
        self.poupanca += renda_liquida * taxa_poupanca

    def _atualizar_estado_psicologico(self) -> float:
        """
        Atualiza `nivel_de_medo` e `ceticismo` com base em:
        1. Influência social (atitudes e decisões dos vizinhos).
        2. Discursos do prefeito (política local).
        3. Eventos climáticos extremos aleatórios (ou fadiga de alerta em anos calmos).
        4. Boatos circulando na cidade (aumentam o ceticismo).
        """
        fracao_preparados = 0.0
        if self.vizinhos:
            n_viz = len(self.vizinhos)
            preparados = sum(
                1
                for v in self.vizinhos
                if v.localizacao in (Localizacao.ALTO_DO_MORRO, Localizacao.ABRIGO_PRIVADO)
            )
            fracao_preparados = preparados / n_viz
            medo_viz = sum(v.nivel_de_medo for v in self.vizinhos) / n_viz
            cet_viz = sum(v.ceticismo for v in self.vizinhos) / n_viz

            # Convergência social e efeito demonstração de vizinhos já preparados
            self.nivel_de_medo += 0.08 * (medo_viz - self.nivel_de_medo) + 0.025 * fracao_preparados
            self.ceticismo += 0.08 * (cet_viz - self.ceticismo) - 0.020 * fracao_preparados

        # Discurso político anual do prefeito (+1 pró-prevenção, 0 neutro, -1 minimizador)
        discurso = self.model.discurso_prefeito
        if discurso > 0:
            self.ceticismo -= 0.015
            self.nivel_de_medo += 0.015
        elif discurso < 0:
            self.ceticismo += 0.015
            self.nivel_de_medo -= 0.015
        else:
            self.nivel_de_medo -= 0.005

        # Evento climático aleatório reforça urgência; anos tranquilos geram fadiga e complacência
        if self.model.evento_climatico_atual:
            self.nivel_de_medo += 0.14 * (1.0 - self.nivel_de_medo) + 0.02
            self.ceticismo -= 0.10 * self.ceticismo + 0.015
        else:
            self.nivel_de_medo -= 0.020
            self.ceticismo += 0.012

        # Boatos reduzem a crença da população (elevam o ceticismo)
        self.ceticismo += 0.030 * self.model.nivel_boatos

        # Âncora cognitiva leve preserva a heterogeneidade individual ao longo das décadas
        self.ceticismo += 0.03 * (self.ceticismo_inicial - self.ceticismo)

        self.nivel_de_medo = _limitar(self.nivel_de_medo)
        self.ceticismo = _limitar(self.ceticismo)
        return fracao_preparados

    def _decidir_preparacao(self, fracao_vizinhos_preparados: float) -> None:
        """Decide se o agente investe em abrigo privado ou se muda para o alto do morro."""
        if self.localizacao == Localizacao.ALTO_DO_MORRO:
            return

        # A proximidade do prazo de 50 anos aumenta a pressão psicológica por ação
        horizonte = max(1, self.model.horizonte_anos)
        urgencia_temporal = (self.model.ano_atual / horizonte) ** 1.5

        propensao = (
            0.38 * self.nivel_de_medo
            + 0.38 * self.crenca
            + 0.14 * fracao_vizinhos_preparados
            + 0.10 * urgencia_temporal
        )
        if propensao < 0.556:
            return

        custo_morro = CUSTO_BASE_MUDANCA_MORRO * self.model.custo_obras
        custo_abrigo = CUSTO_BASE_ABRIGO_PRIVADO * self.model.custo_obras

        if self.poupanca >= custo_morro:
            self.poupanca -= custo_morro
            self.localizacao = Localizacao.ALTO_DO_MORRO
            self.investiu_preparacao = True
            if self.ano_preparacao is None:
                self.ano_preparacao = self.model.ano_atual
        elif self.localizacao == Localizacao.PRAIA and self.poupanca >= custo_abrigo:
            self.poupanca -= custo_abrigo
            self.localizacao = Localizacao.ABRIGO_PRIVADO
            self.investiu_preparacao = True
            if self.ano_preparacao is None:
                self.ano_preparacao = self.model.ano_atual


class CidadeTsunamiModel(mesa.Model):
    """
    Modelo Mesa 3 da cidade costeira enfrentando um tsunami previsto para 50 anos.

    Gerencia o calendário anual, ciclos eleitorais (discursos do prefeito),
    eventos climáticos aleatórios, dinâmica de boatos, arrecadação tributária,
    construção de infraestrutura pública (torres de fuga e muros de contenção)
    e o evento final do tsunami.
    """

    def __init__(self, params: ParametrosSimulacao | None = None, **kwargs: Any) -> None:
        if params is None:
            params = ParametrosSimulacao(**kwargs)
        elif kwargs:
            dados = asdict(params)
            dados.update(kwargs)
            params = ParametrosSimulacao(**dados)

        super().__init__(rng=params.seed)
        self.params: ParametrosSimulacao = params

        # Parâmetros globais acessíveis pelos agentes e pelos painéis
        self.num_habitantes: int = params.num_habitantes
        self.horizonte_anos: int = params.horizonte_anos
        self.custo_obras: float = params.custo_obras
        self.taxa_crenca_inicial: float = params.taxa_crenca_inicial
        self.frequencia_eventos_climaticos: float = params.frequencia_eventos_climaticos
        self.taxa_imposto_municipal: float = params.taxa_imposto_municipal
        self.prob_discurso_pro_prevencao: float = params.prob_discurso_pro_prevencao

        # Variáveis de estado globais
        self.ano_atual: int = 0
        self.fundo_municipal: float = 0.0
        self.arrecadacao_anual: float = 0.0
        self.gasto_infraestrutura_acumulado: float = 0.0

        self.num_torres: int = 0
        self.capacidade_por_torre: int = CAPACIDADE_PADRAO_TORRE
        self.nivel_muro: float = 0.0  # Escala de 0.0 (sem muro) a 1.0 (muro completo)

        self.nivel_boatos: float = _limitar(params.nivel_boatos_inicial, 0.05, 0.95)
        self.mandato_pro_prevencao: bool = bool(
            self.rng.random() < self.prob_discurso_pro_prevencao
        )
        self.discurso_prefeito: int = 1 if self.mandato_pro_prevencao else -1
        self.evento_climatico_atual: bool = False
        self.total_eventos_climaticos: int = 0

        self.tsunami_executado: bool = False
        self.resultado_tsunami: ResultadoTsunami | None = None

        # Criação dos habitantes e montagem da rede social
        self._criar_populacao()
        self._conectar_rede_social(params.num_vizinhos_sociais)

        # Configura coleta de métricas anuais via Mesa DataCollector
        agent_reporters = (
            {
                "Idade": "idade",
                "Renda": "renda",
                "Medo": "nivel_de_medo",
                "Ceticismo": "ceticismo",
                "Localizacao": "localizacao",
            }
            if params.coletar_historico_agentes
            else None
        )
        self.datacollector = mesa.DataCollector(
            model_reporters={
                "Ano": lambda m: m.ano_atual,
                "Praia": lambda m: m._contar_localizacao(Localizacao.PRAIA),
                "Abrigo_Privado": lambda m: m._contar_localizacao(Localizacao.ABRIGO_PRIVADO),
                "Alto_do_Morro": lambda m: m._contar_localizacao(Localizacao.ALTO_DO_MORRO),
                "Preparados_Total": lambda m: (
                    m._contar_localizacao(Localizacao.ABRIGO_PRIVADO)
                    + m._contar_localizacao(Localizacao.ALTO_DO_MORRO)
                ),
                "Medo_Medio": lambda m: float(np.mean([a.nivel_de_medo for a in m.agents])),
                "Ceticismo_Medio": lambda m: float(np.mean([a.ceticismo for a in m.agents])),
                "Crenca_Media": lambda m: float(np.mean([a.crenca for a in m.agents])),
                "Nivel_Boatos": lambda m: m.nivel_boatos,
                "Discurso_Prefeito": lambda m: m.discurso_prefeito,
                "Evento_Climatico": lambda m: int(m.evento_climatico_atual),
                "Fundo_Municipal": lambda m: m.fundo_municipal,
                "Num_Torres": lambda m: m.num_torres,
                "Capacidade_Torres": lambda m: m.num_torres * m.capacidade_por_torre,
                "Nivel_Muro": lambda m: m.nivel_muro,
            },
            agent_reporters=agent_reporters,
        )
        self.datacollector.collect(self)

    def _criar_populacao(self) -> None:
        """Instancia os N habitantes com distribuições heterogêneas de idade, renda e crença."""
        ceticismo_medio_inicial = 1.0 - self.taxa_crenca_inicial
        for _ in range(self.num_habitantes):
            idade = int(self.rng.integers(18, 76))
            renda = float(np.clip(self.rng.lognormal(mean=3.85, sigma=0.55), 15.0, 350.0))
            ceticismo = float(
                np.clip(self.rng.normal(loc=ceticismo_medio_inicial, scale=0.14), 0.02, 0.98)
            )
            medo_base = 0.15 + 0.35 * (1.0 - ceticismo)
            nivel_de_medo = float(
                np.clip(medo_base + self.rng.normal(loc=0.0, scale=0.12), 0.02, 0.95)
            )
            HabitanteAgent(
                model=self,
                idade=idade,
                renda=renda,
                nivel_de_medo=nivel_de_medo,
                ceticismo=ceticismo,
            )

    def _conectar_rede_social(self, num_vizinhos: int) -> None:
        """Atribui a cada habitante uma vizinhança social aleatória sem auto-conexões."""
        agentes = list(self.agents)
        total = len(agentes)
        k = min(num_vizinhos, max(0, total - 1))
        if k == 0:
            return

        for idx, agente in enumerate(agentes):
            indices = self.rng.choice(total - 1, size=k, replace=False)
            vizinhos: list[HabitanteAgent] = []
            for j in indices:
                alvo_idx = int(j) if int(j) < idx else int(j) + 1
                vizinhos.append(agentes[alvo_idx])
            agente.vizinhos = vizinhos

    def _contar_localizacao(self, local: str) -> int:
        """Conta quantos agentes estão atualmente em uma dada localização."""
        return sum(1 for a in self.agents if a.localizacao == local)

    def _atualizar_politica_e_ambiente(self) -> None:
        """Atualiza mandato do prefeito, discurso do ano, evento climático e boatos."""
        # Eleições municipais a cada 4 anos; medo médio da população influencia o pleito
        if self.ano_atual == 1 or (self.ano_atual - 1) % 4 == 0:
            medo_medio = float(np.mean([a.nivel_de_medo for a in self.agents]))
            prob_eleger_prevencao = _limitar(
                0.7 * self.prob_discurso_pro_prevencao + 0.3 * medo_medio,
                0.05,
                0.95,
            )
            self.mandato_pro_prevencao = bool(self.rng.random() < prob_eleger_prevencao)

        # Discurso anual alinhado ao mandato, com ruído ocasional de discurso neutro
        sorteio = float(self.rng.random())
        if self.mandato_pro_prevencao:
            self.discurso_prefeito = 1 if sorteio < 0.80 else 0
        else:
            self.discurso_prefeito = -1 if sorteio < 0.70 else 0

        # Sorteio do evento climático costeiro (ex.: ressaca, tremor leve, alarme)
        self.evento_climatico_atual = bool(
            self.rng.random() < self.frequencia_eventos_climaticos
        )
        if self.evento_climatico_atual:
            self.total_eventos_climaticos += 1

        # Boatos crescem em anos calmos ou com discurso negacionista e caem após eventos reais
        delta_boatos = 0.015 if not self.evento_climatico_atual else -0.14
        if self.discurso_prefeito < 0:
            delta_boatos += 0.025
        elif self.discurso_prefeito > 0:
            delta_boatos -= 0.015
        self.nivel_boatos = _limitar(self.nivel_boatos + delta_boatos, 0.05, 0.95)

    def _investir_infraestrutura_municipal(self) -> None:
        """
        Converte parte do fundo municipal em torres de fuga verticais e módulos de muro.
        Prefeitos pró-prevenção investem continuamente; na última década antes do tsunami,
        o temor coletivo também pressiona por obras emergenciais mesmo em gestões céticas.
        """
        medo_medio = float(np.mean([a.nivel_de_medo for a in self.agents]))
        anos_restantes = self.horizonte_anos - self.ano_atual
        modo_emergencia = anos_restantes <= 10 and medo_medio >= 0.45

        if not self.mandato_pro_prevencao and not modo_emergencia:
            return

        custo_torre = CUSTO_BASE_TORRE_PUBLICA * self.custo_obras
        custo_muro = CUSTO_BASE_MODULO_MURO * self.custo_obras

        # Capacidade de torres limitada ao número atual de habitantes ainda na praia
        na_praia = self._contar_localizacao(Localizacao.PRAIA)
        # Alterna entre muros e torres enquanto houver orçamento e demanda
        progrediu = True
        while progrediu:
            progrediu = False
            capacidade_atual = self.num_torres * self.capacidade_por_torre
            precisa_torre = capacidade_atual < na_praia
            precisa_muro = self.nivel_muro < 1.0 - 1e-9

            # Prioriza equilibrar muro (até 50% inicialmente) e torres de evacuação
            construir_torre_primeiro = precisa_torre and (
                not precisa_muro or (self.num_torres * 0.12 <= self.nivel_muro)
            )

            if construir_torre_primeiro and self.fundo_municipal >= custo_torre:
                self.fundo_municipal -= custo_torre
                self.gasto_infraestrutura_acumulado += custo_torre
                self.num_torres += 1
                progrediu = True
            elif precisa_muro and self.fundo_municipal >= custo_muro:
                self.fundo_municipal -= custo_muro
                self.gasto_infraestrutura_acumulado += custo_muro
                self.nivel_muro = _limitar(self.nivel_muro + INCREMENTO_MODULO_MURO)
                progrediu = True
            elif precisa_torre and self.fundo_municipal >= custo_torre:
                self.fundo_municipal -= custo_torre
                self.gasto_infraestrutura_acumulado += custo_torre
                self.num_torres += 1
                progrediu = True

    def step(self) -> None:
        """Avança a simulação em 1 ano."""
        self.ano_atual += 1
        self._atualizar_politica_e_ambiente()

        self.arrecadacao_anual = 0.0
        self.agents.shuffle_do("step")

        self.fundo_municipal += self.arrecadacao_anual
        self._investir_infraestrutura_municipal()
        self.datacollector.collect(self)

    def executar_tsunami(self) -> ResultadoTsunami:
        """
        Simula o impacto final do tsunami após o término do horizonte de preparação:
        1. Habitantes que permaneceram na praia tentam evacuar para as torres públicas.
        2. Calcula-se a sobrevivência individual segundo a localização final e o nível dos muros.
        """
        if self.tsunami_executado and self.resultado_tsunami is not None:
            return self.resultado_tsunami

        capacidade_torres = self.num_torres * self.capacidade_por_torre
        candidatos_praia = [a for a in self.agents if a.localizacao == Localizacao.PRAIA]

        # Agentes mais atentos (menor ceticismo, maior medo) e mais jovens chegam antes às torres
        vagas_ocupadas = 0
        if capacidade_torres > 0 and candidatos_praia:
            candidatos_ordenados = sorted(
                candidatos_praia,
                key=lambda a: (
                    a.crenca
                    + 0.5 * a.nivel_de_medo
                    - 0.005 * a.idade
                    + float(self.rng.uniform(-0.08, 0.08))
                ),
                reverse=True,
            )
            for agente in candidatos_ordenados[:capacidade_torres]:
                agente.localizacao = Localizacao.TORRE
                vagas_ocupadas += 1

        # Probabilidades de sobrevivência por localização final, moduladas pelos muros de contenção
        prob_por_local: dict[str, float] = {
            Localizacao.ALTO_DO_MORRO: 0.98,
            Localizacao.TORRE: 0.90 + 0.05 * self.nivel_muro,
            Localizacao.ABRIGO_PRIVADO: 0.62 + 0.26 * self.nivel_muro,
            Localizacao.PRAIA: 0.08 + 0.27 * self.nivel_muro,
        }

        ordem_locais = [
            Localizacao.ALTO_DO_MORRO,
            Localizacao.TORRE,
            Localizacao.ABRIGO_PRIVADO,
            Localizacao.PRAIA,
        ]
        contagem: dict[str, dict[str, int]] = {
            loc: {"total": 0, "sobreviventes": 0, "vitimas": 0} for loc in ordem_locais
        }

        total_sobreviventes = 0
        for agente in self.agents:
            prob = prob_por_local[agente.localizacao]
            sobreviveu = bool(self.rng.random() < prob)
            agente.sobreviveu = sobreviveu

            bucket = contagem[agente.localizacao]
            bucket["total"] += 1
            if sobreviveu:
                bucket["sobreviventes"] += 1
                total_sobreviventes += 1
            else:
                bucket["vitimas"] += 1

        por_localizacao: dict[str, dict[str, float | int]] = {}
        for loc in ordem_locais:
            tot = contagem[loc]["total"]
            sob = contagem[loc]["sobreviventes"]
            vit = contagem[loc]["vitimas"]
            por_localizacao[loc] = {
                "rotulo": ROTULOS_LOCALIZACAO[loc],
                "total": tot,
                "sobreviventes": sob,
                "vitimas": vit,
                "taxa_sobrevivencia": (sob / tot) if tot > 0 else 0.0,
            }

        total_hab = len(self.agents)
        self.tsunami_executado = True
        self.resultado_tsunami = ResultadoTsunami(
            total_habitantes=total_hab,
            total_sobreviventes=total_sobreviventes,
            total_vitimas=total_hab - total_sobreviventes,
            taxa_sobrevivencia=(total_sobreviventes / total_hab) if total_hab > 0 else 0.0,
            por_localizacao=por_localizacao,
            torres_construidas=self.num_torres,
            capacidade_torres=capacidade_torres,
            vagas_ocupadas_torres=vagas_ocupadas,
            nivel_muro=self.nivel_muro,
        )
        return self.resultado_tsunami

    def executar_simulacao_completa(self) -> ResultadoTsunami:
        """Executa todos os anos restantes até o horizonte e dispara o tsunami final."""
        anos_restantes = max(0, self.horizonte_anos - self.ano_atual)
        for _ in range(anos_restantes):
            self.step()
        return self.executar_tsunami()

    def obter_dataframe_modelo(self) -> pd.DataFrame:
        """Retorna a série temporal anual coletada pelo `DataCollector`."""
        df = self.datacollector.get_model_vars_dataframe().reset_index(drop=True)
        return df

    def obter_dataframe_agentes(self) -> pd.DataFrame:
        """Retorna um DataFrame com o estado atual/final de todos os habitantes."""
        registros = [
            {
                "id": agente.unique_id,
                "idade": agente.idade,
                "renda": round(agente.renda, 2),
                "poupanca": round(agente.poupanca, 2),
                "nivel_de_medo": round(agente.nivel_de_medo, 4),
                "ceticismo": round(agente.ceticismo, 4),
                "crenca": round(agente.crenca, 4),
                "localizacao": agente.localizacao,
                "localizacao_rotulo": ROTULOS_LOCALIZACAO[agente.localizacao],
                "investiu_preparacao": agente.investiu_preparacao,
                "ano_preparacao": agente.ano_preparacao,
                "sobreviveu": agente.sobreviveu,
            }
            for agente in self.agents
        ]
        return pd.DataFrame(registros)
