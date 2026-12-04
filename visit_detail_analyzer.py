# visit_detail_analyzer.py
# Módulo de análise detalhada por visita (drop, use and no save).
# Analisa permanência, intervalos entre visitas, clientes não visitados e horários de início/fim.

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta
from pathlib import Path
from typing import Optional

import pandas as pd


# ---------------------------------------------------------------------------
# Constantes e mapeamento de colunas esperadas
# ---------------------------------------------------------------------------

COLUNAS_DETALHE = {
    "id_visita":     "ID_VISITA",
    "cod_cliente":   "COD_CLIENTE",
    "status":        "Status Visita",
    "gestor":        "Gestor Atualizado",
    "vendedor":      "Nome Vendedor",
    "hora_inicio":   "Hora_Inicio_Tarefa",
    "hora_fim":      "Hora_Final_Tarefa",
    "tempo_visita":  "Tempo em Visita",
}

DEFAULT_MIN_VISITA_MIN: int = 7
DEFAULT_MAX_VISITA_MIN: int = 120       # 2 horas
DEFAULT_MAX_INTERVALO_MIN: int = 30
DEFAULT_HORA_INICIO: time = time(8, 30)
DEFAULT_HORA_FIM: time = time(17, 0)


# ---------------------------------------------------------------------------
# Estruturas de dados
# ---------------------------------------------------------------------------

@dataclass
class VisitaDetalhe:
    id_visita: str
    cod_cliente: str
    status: str
    realizada: bool
    hora_inicio: Optional[datetime]
    hora_fim: Optional[datetime]
    duracao_min: Optional[float]


@dataclass
class IntervaloVisita:
    data: date
    inicio: datetime
    fim: datetime
    duracao_min: float
    cliente_anterior: str
    cliente_proximo: str


@dataclass
class AnaliseVendedorDetalhe:
    vendedor: str
    primeiro_nome: str
    gestor: str
    total_visitas: int = 0
    total_realizadas: int = 0
    total_nao_realizadas: int = 0
    clientes_nao_visitados: list[str] = field(default_factory=list)

    primeiro_inicio: Optional[datetime] = None
    ultimo_fim: Optional[datetime] = None
    iniciou_fora_horario: bool = False
    finalizou_antes_horario: bool = False
    horarios_inicio_fora: list[datetime] = field(default_factory=list)
    horarios_fim_antes: list[datetime] = field(default_factory=list)

    tempo_total_atendimento_min: float = 0.0
    visitas_abaixo_min: list[VisitaDetalhe] = field(default_factory=list)
    visitas_acima_max: list[VisitaDetalhe] = field(default_factory=list)
    intervalos_acima_max: list[IntervaloVisita] = field(default_factory=list)

    # Todas as visitas realizadas ordenadas (para inspeção detalhada)
    visitas_realizadas: list[VisitaDetalhe] = field(default_factory=list)

    @property
    def tem_ocorrencia(self) -> bool:
        return bool(
            self.iniciou_fora_horario
            or self.finalizou_antes_horario
            or self.total_nao_realizadas > 0
            or self.visitas_abaixo_min
            or self.visitas_acima_max
            or self.intervalos_acima_max
        )


@dataclass
class ResultadoAnaliseDetalhada:
    gestor_selecionado: Optional[str]
    gestores_disponiveis: list[str]
    vendedores: list[AnaliseVendedorDetalhe]
    min_visita_min: int
    max_visita_min: int
    max_intervalo_min: int
    hora_inicio_esperada: time
    hora_fim_esperada: time

    @property
    def total_vendedores(self) -> int:
        return len(self.vendedores)

    @property
    def total_visitas(self) -> int:
        return sum(v.total_visitas for v in self.vendedores)

    @property
    def total_realizadas(self) -> int:
        return sum(v.total_realizadas for v in self.vendedores)

    @property
    def total_nao_realizadas(self) -> int:
        return sum(v.total_nao_realizadas for v in self.vendedores)


# ---------------------------------------------------------------------------
# Helpers de normalização e parsing
# ---------------------------------------------------------------------------

def _normalizar_texto(texto: object) -> str:
    if texto is None or (isinstance(texto, float) and pd.isna(texto)):
        return ""
    s = str(texto).strip().upper()
    s = unicodedata.normalize("NFKD", s)
    return "".join(ch for ch in s if not unicodedata.combining(ch))


def _extrair_primeiro_nome(nome: str) -> str:
    partes = str(nome).strip().split()
    return partes[0].upper() if partes else ""


def _formatar_nome_curto(nome: object) -> str:
    if pd.isna(nome):
        return ""
    partes = str(nome).strip().split()
    if not partes:
        return ""
    if len(partes) == 1:
        return partes[0]
    return f"{partes[0]} {partes[-1]}"


def _is_visita_realizada(status: object) -> bool:
    norm = _normalizar_texto(status)
    if not norm:
        return False
    if "NAO" in norm or "CANCELAD" in norm or "PENDENT" in norm or "ABERT" in norm:
        return False
    return "REALIZAD" in norm


def _parse_tempo_em_visita(valor: object) -> Optional[float]:
    """
    Converte strings como:
      - '0 hora(s) e 13 minuto(s)' -> 13.0
      - '1 hora(s) e 51 minuto(s)' -> 111.0
      - '01:25:00' ou '01:25' -> 85.0
      - '45' -> 45.0
    """
    if valor is None or (isinstance(valor, float) and pd.isna(valor)):
        return None
    if isinstance(valor, (int, float)):
        return float(valor)

    s = str(valor).strip()
    if not s or s.lower() in ("nan", "none", "nat"):
        return None

    norm = _normalizar_texto(s)
    m_pt = re.search(r"(\d+)\s*HORA.*?(\d+)\s*MINUT", norm)
    if m_pt:
        horas = int(m_pt.group(1))
        minutos = int(m_pt.group(2))
        return float(horas * 60 + minutos)

    m_h = re.fullmatch(r"(\d+)\s*H(?:ORA)?S?", norm)
    if m_h:
        return float(int(m_h.group(1)) * 60)

    m_m = re.fullmatch(r"(\d+)\s*M(?:IN|INUTO)?S?", norm)
    if m_m:
        return float(int(m_m.group(1)))

    m_hm = re.fullmatch(r"(\d{1,2}):(\d{2})(?::(\d{2}))?", s)
    if m_hm:
        h, m, sec = int(m_hm.group(1)), int(m_hm.group(2)), int(m_hm.group(3) or 0)
        return float(h * 60 + m + sec / 60.0)

    try:
        return float(s.replace(",", "."))
    except ValueError:
        return None


def _parse_datetime(valor: object) -> Optional[datetime]:
    """
    Converte datas/horas provenientes de Excel ou CSV:
      - datetime / pd.Timestamp nativos
      - '12/3/2026 8:00:28 AM' (formato US com AM/PM)
      - '03/12/2026 08:00:28' (formato BR 24h)
      - '2026-12-03 08:00:28' (ISO)
    """
    if valor is None or (isinstance(valor, float) and pd.isna(valor)):
        return None
    if isinstance(valor, pd.Timestamp):
        return None if pd.isna(valor) else valor.to_pydatetime()
    if isinstance(valor, datetime):
        return valor

    s = str(valor).strip()
    if not s or s.lower() in ("nan", "none", "nat"):
        return None

    # Se contém AM/PM, geralmente vem no padrão MM/DD/YYYY (exportação Excel/PowerBI EN-US)
    if re.search(r"\b(AM|PM)\b", s, re.IGNORECASE):
        for fmt in ("%m/%d/%Y %I:%M:%S %p", "%m/%d/%Y %I:%M %p", "%d/%m/%Y %I:%M:%S %p", "%d/%m/%Y %I:%M %p"):
            try:
                return datetime.strptime(s, fmt)
            except ValueError:
                continue
        parsed = pd.to_datetime(s, errors="coerce")
        return None if pd.isna(parsed) else parsed.to_pydatetime()

    # Formatos ISO explícitos
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M", "%Y-%m-%dT%H:%M:%S"):
        try:
            return datetime.strptime(s, fmt)
        except ValueError:
            continue

    # Formatos DD/MM/YYYY 24h
    for fmt in ("%d/%m/%Y %H:%M:%S", "%d/%m/%Y %H:%M", "%d-%m-%Y %H:%M:%S", "%d-%m-%Y %H:%M"):
        try:
            return datetime.strptime(s, fmt)
        except ValueError:
            continue

    parsed = pd.to_datetime(s, dayfirst=True, errors="coerce")
    return None if pd.isna(parsed) else parsed.to_pydatetime()


def formatar_hora_br(dt: datetime | time) -> str:
    """Formata horário no padrão '13h' (quando minuto == 0) ou '13h07'."""
    if dt.minute == 0:
        return f"{dt.hour:02d}h"
    return f"{dt.hour:02d}h{dt.minute:02d}"


def formatar_duracao_br(minutos: float) -> str:
    """
    Formata minutos em estilo natural:
      - 360 -> '6h'
      - 1212 -> '20h12min'
      - 189 -> '3h09min'
      - 45 -> '45min'
    """
    total_min = max(0, int(round(minutos)))
    horas = total_min // 60
    mins = total_min % 60
    if horas == 0:
        return f"{mins}min"
    if mins == 0:
        return f"{horas}h"
    return f"{horas}h{mins:02d}min"


# ---------------------------------------------------------------------------
# Carregamento em memória (drop, use and no save)
# ---------------------------------------------------------------------------

def _detectar_separador_csv(texto_amostra: str) -> str:
    """Detecta o delimitador CSV a partir da primeira linha, evitando falsos positivos com espaços."""
    primeira_linha = texto_amostra.splitlines()[0] if texto_amostra else ""
    candidatos = ("|", ";", "\t", ",")
    melhor_sep = ","
    melhor_contagem = 0
    for sep in candidatos:
        contagem = primeira_linha.count(sep)
        if contagem > melhor_contagem:
            melhor_contagem = contagem
            melhor_sep = sep
    return melhor_sep


def _ler_csv_seguro(filepath: str | Path | object) -> pd.DataFrame:
    is_file_like = hasattr(filepath, "read")
    encodings = ("utf-8-sig", "latin1")
    last_err: Exception | None = None

    for enc in encodings:
        try:
            if is_file_like:
                filepath.seek(0)
                amostra_raw = filepath.read(4096)
                amostra = amostra_raw.decode(enc) if isinstance(amostra_raw, bytes) else str(amostra_raw)
                sep = _detectar_separador_csv(amostra)
                filepath.seek(0)
                return pd.read_csv(filepath, sep=sep, encoding=enc)
            else:
                with open(str(filepath), "r", encoding=enc) as f:
                    amostra = f.read(4096)
                sep = _detectar_separador_csv(amostra)
                return pd.read_csv(filepath, sep=sep, encoding=enc)
        except UnicodeDecodeError as exc:
            last_err = exc
            continue

    raise last_err or ValueError("Não foi possível decodificar o arquivo CSV.")


def _ler_tabela_bruta(filepath: str | Path | object, sheet: int | str = 0) -> pd.DataFrame:
    is_file_like = hasattr(filepath, "read")

    if is_file_like:
        filename = getattr(filepath, "name", "")
        lower = filename.lower()
        if lower.endswith((".xlsx", ".xls", ".xlsm")):
            filepath.seek(0)
            return pd.read_excel(filepath, sheet_name=sheet)
        if lower.endswith(".csv"):
            return _ler_csv_seguro(filepath)
        raise ValueError(f"Formato não suportado para o arquivo: {filename}")

    path = Path(str(filepath))
    if not path.exists():
        raise FileNotFoundError(f"Arquivo não encontrado: {path}")

    suffix = path.suffix.lower()
    if suffix in (".xlsx", ".xls", ".xlsm"):
        return pd.read_excel(path, sheet_name=sheet)
    if suffix == ".csv":
        return _ler_csv_seguro(path)
    raise ValueError(f"Formato não suportado: {path.suffix}")


def _mapear_colunas(colunas_arquivo: list[str]) -> dict[str, str]:
    """Mapeia nomes reais do arquivo para as chaves internas de COLUNAS_DETALHE."""
    norm_para_real = {_normalizar_texto(c): str(c) for c in colunas_arquivo}
    mapeamento: dict[str, str] = {}
    faltantes: list[str] = []

    for chave, nome_esperado in COLUNAS_DETALHE.items():
        norm_esp = _normalizar_texto(nome_esperado)
        if norm_esp in norm_para_real:
            mapeamento[norm_para_real[norm_esp]] = chave
        else:
            faltantes.append(nome_esperado)

    if faltantes:
        raise ValueError(
            "Colunas obrigatórias não encontradas na planilha detalhada:\n  "
            + "\n  ".join(faltantes)
            + "\n\nColunas encontradas:\n  "
            + "\n  ".join(str(c) for c in colunas_arquivo)
        )
    return mapeamento


def load_visitas_detalhe(filepath: str | Path | object, sheet: int | str = 0) -> pd.DataFrame:
    """
    Carrega e normaliza a planilha de visitas detalhadas em memória (sem salvar em disco).
    """
    raw = _ler_tabela_bruta(filepath, sheet=sheet)
    raw.columns = [str(c).strip() for c in raw.columns]

    rename_map = _mapear_colunas(list(raw.columns))
    df = raw[list(rename_map.keys())].rename(columns=rename_map).copy()

    df["id_visita"] = df["id_visita"].fillna("").astype(str).str.strip()
    df["cod_cliente"] = df["cod_cliente"].fillna("").astype(str).str.strip()
    df["status"] = df["status"].fillna("").astype(str).str.strip()
    df["gestor"] = df["gestor"].fillna("").astype(str).str.strip()
    df["vendedor_completo"] = df["vendedor"].fillna("").astype(str).str.strip()
    df["vendedor"] = df["vendedor_completo"].apply(_formatar_nome_curto)

    df["realizada"] = df["status"].apply(_is_visita_realizada)
    df["dt_inicio"] = df["hora_inicio"].apply(_parse_datetime)
    df["dt_fim"] = df["hora_fim"].apply(_parse_datetime)
    df["tempo_planilha_min"] = df["tempo_visita"].apply(_parse_tempo_em_visita)

    def _calc_duracao(row: pd.Series) -> Optional[float]:
        dt_i = row["dt_inicio"]
        dt_f = row["dt_fim"]
        if pd.notna(dt_i) and pd.notna(dt_f):
            # Se dt_f parecer anterior (virada rara), fallback para planilha
            delta = (dt_f - dt_i).total_seconds() / 60.0
            if delta >= 0:
                return delta
        tp = row["tempo_planilha_min"]
        return float(tp) if pd.notna(tp) else None

    df["duracao_min"] = df.apply(_calc_duracao, axis=1)

    # Remove linhas vazias sem vendedor
    df = df[df["vendedor"] != ""].reset_index(drop=True)
    return df


# ---------------------------------------------------------------------------
# Motor de Análise Detalhada
# ---------------------------------------------------------------------------

def analisar_visitas_detalhe(
    df: pd.DataFrame,
    gestor: Optional[str] = None,
    min_visita_min: int = DEFAULT_MIN_VISITA_MIN,
    max_visita_min: int = DEFAULT_MAX_VISITA_MIN,
    max_intervalo_min: int = DEFAULT_MAX_INTERVALO_MIN,
    hora_inicio_esperada: time = DEFAULT_HORA_INICIO,
    hora_fim_esperada: time = DEFAULT_HORA_FIM,
) -> ResultadoAnaliseDetalhada:
    """
    Analisa detalhadamente as visitas de cada vendedor conforme regras de permanência,
    intervalo entre visitas, clientes não visitados e janela de atendimento.
    """
    gestores_disponiveis = sorted(g for g in df["gestor"].dropna().unique().tolist() if g)

    df_work = df.copy()
    if gestor:
        df_work = df_work[df_work["gestor"].str.lower() == gestor.lower()].copy()
        if df_work.empty:
            raise ValueError(f"Nenhum registro encontrado para o coordenador: '{gestor}'")

    vendedores_analise: list[AnaliseVendedorDetalhe] = []

    for nome_vendedor, grp in df_work.groupby("vendedor", sort=True):
        gestor_vendedor = grp["gestor"].iloc[0] if not grp["gestor"].empty else ""
        nome_completo = grp["vendedor_completo"].iloc[0] if "vendedor_completo" in grp.columns else nome_vendedor
        analise = AnaliseVendedorDetalhe(
            vendedor=str(nome_vendedor),
            primeiro_nome=_extrair_primeiro_nome(str(nome_completo or nome_vendedor)),
            gestor=str(gestor_vendedor),
            total_visitas=len(grp),
        )

        realizadas_objs: list[VisitaDetalhe] = []

        for _, row in grp.iterrows():
            dt_i = None if pd.isna(row["dt_inicio"]) else row["dt_inicio"].to_pydatetime() if hasattr(row["dt_inicio"], "to_pydatetime") else row["dt_inicio"]
            dt_f = None if pd.isna(row["dt_fim"]) else row["dt_fim"].to_pydatetime() if hasattr(row["dt_fim"], "to_pydatetime") else row["dt_fim"]
            dur = None if pd.isna(row["duracao_min"]) else float(row["duracao_min"])

            visita = VisitaDetalhe(
                id_visita=str(row["id_visita"]),
                cod_cliente=str(row["cod_cliente"]),
                status=str(row["status"]),
                realizada=bool(row["realizada"]),
                hora_inicio=dt_i,
                hora_fim=dt_f,
                duracao_min=dur,
            )

            if not visita.realizada:
                analise.total_nao_realizadas += 1
                if visita.cod_cliente:
                    analise.clientes_nao_visitados.append(visita.cod_cliente)
            else:
                analise.total_realizadas += 1
                realizadas_objs.append(visita)

                if dur is not None:
                    analise.tempo_total_atendimento_min += dur
                    if dur < min_visita_min:
                        analise.visitas_abaixo_min.append(visita)
                    elif dur > max_visita_min:
                        analise.visitas_acima_max.append(visita)

        # Ordena visitas realizadas cronologicamente
        realizadas_com_hora = [v for v in realizadas_objs if v.hora_inicio is not None]
        realizadas_sem_hora = [v for v in realizadas_objs if v.hora_inicio is None]
        realizadas_com_hora.sort(key=lambda v: (v.hora_inicio, v.hora_fim or v.hora_inicio, v.id_visita))
        analise.visitas_realizadas = realizadas_com_hora + realizadas_sem_hora

        if realizadas_com_hora:
            analise.primeiro_inicio = realizadas_com_hora[0].hora_inicio
            com_fim = [v for v in realizadas_com_hora if v.hora_fim is not None]
            if com_fim:
                ultimo = max(com_fim, key=lambda v: v.hora_fim)  # type: ignore[arg-type]
                analise.ultimo_fim = ultimo.hora_fim

            # Verifica janela por dia (para suportar planilhas com 1 ou múltiplos dias)
            por_dia: dict[date, list[VisitaDetalhe]] = {}
            for v in realizadas_com_hora:
                por_dia.setdefault(v.hora_inicio.date(), []).append(v)  # type: ignore[union-attr]

            for dia, lista_dia in sorted(por_dia.items()):
                lista_dia.sort(key=lambda v: (v.hora_inicio, v.hora_fim or v.hora_inicio, v.id_visita))
                primeiro_dia = lista_dia[0].hora_inicio
                if primeiro_dia and primeiro_dia.time() > hora_inicio_esperada:
                    analise.iniciou_fora_horario = True
                    analise.horarios_inicio_fora.append(primeiro_dia)

                com_fim_dia = [v for v in lista_dia if v.hora_fim is not None]
                if com_fim_dia:
                    ultimo_dia = max(com_fim_dia, key=lambda v: v.hora_fim).hora_fim  # type: ignore[arg-type]
                    if ultimo_dia and ultimo_dia.time() < hora_fim_esperada:
                        analise.finalizou_antes_horario = True
                        analise.horarios_fim_antes.append(ultimo_dia)

                # Calcula intervalos entre visitas consecutivas no mesmo dia
                for idx in range(1, len(lista_dia)):
                    ant = lista_dia[idx - 1]
                    atual = lista_dia[idx]
                    if ant.hora_fim is not None and atual.hora_inicio is not None:
                        gap_min = (atual.hora_inicio - ant.hora_fim).total_seconds() / 60.0
                        if gap_min > max_intervalo_min:
                            analise.intervalos_acima_max.append(
                                IntervaloVisita(
                                    data=dia,
                                    inicio=ant.hora_fim,
                                    fim=atual.hora_inicio,
                                    duracao_min=gap_min,
                                    cliente_anterior=ant.cod_cliente,
                                    cliente_proximo=atual.cod_cliente,
                                )
                            )

        vendedores_analise.append(analise)

    return ResultadoAnaliseDetalhada(
        gestor_selecionado=gestor,
        gestores_disponiveis=gestores_disponiveis,
        vendedores=vendedores_analise,
        min_visita_min=min_visita_min,
        max_visita_min=max_visita_min,
        max_intervalo_min=max_intervalo_min,
        hora_inicio_esperada=hora_inicio_esperada,
        hora_fim_esperada=hora_fim_esperada,
    )


# ---------------------------------------------------------------------------
# Gerador de Mensagens Personalizadas
# ---------------------------------------------------------------------------

def gerar_mensagem_vendedor(
    analise: AnaliseVendedorDetalhe,
    usar_primeiro_nome: bool = True,
    incluir_horario_inicio: bool = True,
    incluir_horario_fim: bool = True,
    incluir_nao_visitados: bool = True,
    incluir_tempo_abaixo: bool = True,
    incluir_tempo_acima: bool = True,
    incluir_intervalos: bool = True,
    incluir_tempo_total: bool = False,
) -> str:
    """
    Gera a mensagem personalizada no padrão natural solicitado para o vendedor.
    Retorna string vazia caso não haja nenhum item selecionado/aplicável.
    """
    nome = analise.primeiro_nome if usar_primeiro_nome else analise.vendedor.upper()
    partes: list[str] = []

    faltas = analise.total_nao_realizadas
    texto_faltas = f"deixando {faltas} {'cliente' if faltas == 1 else 'clientes'} sem atendimento"

    usou_faltas = False

    if incluir_horario_inicio and analise.iniciou_fora_horario:
        dt_ini = analise.horarios_inicio_fora[0] if analise.horarios_inicio_fora else analise.primeiro_inicio
        hora_str = f" ({formatar_hora_br(dt_ini)})" if dt_ini else ""
        if incluir_nao_visitados and faltas > 0:
            partes.append(f"Iniciou os atendimentos fora do horário inicial{hora_str}, {texto_faltas}.")
            usou_faltas = True
        else:
            partes.append(f"Iniciou os atendimentos fora do horário inicial{hora_str}.")

    if incluir_horario_fim and analise.finalizou_antes_horario:
        dt_fim = analise.horarios_fim_antes[-1] if analise.horarios_fim_antes else analise.ultimo_fim
        hora_str = f" {formatar_hora_br(dt_fim)}" if dt_fim else ""
        if incluir_nao_visitados and faltas > 0 and not usou_faltas:
            partes.append(f"Finalizou as visitas{hora_str} {texto_faltas}.")
            usou_faltas = True
        else:
            partes.append(f"Finalizou as visitas{hora_str}.")

    if incluir_nao_visitados and faltas > 0 and not usou_faltas:
        partes.append(f"Deixou {faltas} {'cliente' if faltas == 1 else 'clientes'} sem atendimento.")

    if incluir_tempo_abaixo and analise.visitas_abaixo_min:
        qtd = len(analise.visitas_abaixo_min)
        if qtd == 1:
            partes.append("Foi identificada visita com tempo de permanência abaixo do esperado no cliente.")
        else:
            partes.append("Foram identificadas algumas visitas com tempo de permanência abaixo do esperado no cliente.")

    if incluir_tempo_acima and analise.visitas_acima_max:
        qtd = len(analise.visitas_acima_max)
        if qtd == 1:
            partes.append("Foi identificada visita com tempo de permanência acima do máximo esperado no cliente.")
        else:
            partes.append("Foram identificadas visitas com tempo de permanência acima do máximo esperado no cliente.")

    if incluir_intervalos and analise.intervalos_acima_max:
        for iv in analise.intervalos_acima_max:
            ini = formatar_hora_br(iv.inicio)
            fim = formatar_hora_br(iv.fim)
            dur = formatar_duracao_br(iv.duracao_min)
            partes.append(f"Intervalo entre visitas: das {ini} às {fim} — {dur}.")

    if incluir_tempo_total and analise.total_realizadas > 0:
        total_fmt = formatar_duracao_br(analise.tempo_total_atendimento_min)
        partes.append(f"Tempo em atendimento: {total_fmt}")

    if not partes:
        return ""

    if len(partes) == 1:
        return f"{nome} - {partes[0]}"
    return f"{nome} - " + " ".join(partes)


def gerar_mensagens_lote(
    vendedores: list[AnaliseVendedorDetalhe],
    **kwargs,
) -> str:
    """Compila as mensagens de uma lista de vendedores, uma por linha."""
    linhas = []
    for v in vendedores:
        msg = gerar_mensagem_vendedor(v, **kwargs)
        if msg:
            linhas.append(msg)
    return "\n".join(linhas)
