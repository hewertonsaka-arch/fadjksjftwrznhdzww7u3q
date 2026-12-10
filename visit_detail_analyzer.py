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
DEFAULT_TOLERANCIA_HORARIO_MIN: int = 10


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
    tolerancia_horario_min: int = 0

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

    def _extrair_data_visita(row: pd.Series) -> Optional[date]:
        if pd.notna(row["dt_inicio"]):
            dt = row["dt_inicio"]
            return dt.date() if hasattr(dt, "date") else None
        if pd.notna(row["dt_fim"]):
            dt = row["dt_fim"]
            return dt.date() if hasattr(dt, "date") else None
        m = re.search(r"(\d{2}/\d{2}/\d{4})", str(row["id_visita"]))
        if m:
            try:
                return datetime.strptime(m.group(1), "%d/%m/%Y").date()
            except ValueError:
                return None
        return None

    df["data_visita"] = df.apply(_extrair_data_visita, axis=1)

    # Remove linhas vazias sem vendedor
    df = df[df["vendedor"] != ""].reset_index(drop=True)
    return df


# ---------------------------------------------------------------------------
# Motor de Análise Detalhada
# ---------------------------------------------------------------------------

def _aplicar_tolerancia_horario(
    hora_inicio: time,
    hora_fim: time,
    tolerancia_min: int,
) -> tuple[time, time]:
    """Calcula os limites efetivos de início e fim considerando a tolerância em minutos."""
    if tolerancia_min <= 0:
        return hora_inicio, hora_fim
    ref = date(2000, 1, 1)
    dt_ini = datetime.combine(ref, hora_inicio) + timedelta(minutes=tolerancia_min)
    dt_fim = datetime.combine(ref, hora_fim) - timedelta(minutes=tolerancia_min)
    limite_ini = time(23, 59, 59) if dt_ini.date() > ref else dt_ini.time()
    limite_fim = time(0, 0, 0) if dt_fim.date() < ref else dt_fim.time()
    return limite_ini, limite_fim


def analisar_visitas_detalhe(
    df: pd.DataFrame,
    gestor: Optional[str] = None,
    min_visita_min: int = DEFAULT_MIN_VISITA_MIN,
    max_visita_min: int = DEFAULT_MAX_VISITA_MIN,
    max_intervalo_min: int = DEFAULT_MAX_INTERVALO_MIN,
    hora_inicio_esperada: time = DEFAULT_HORA_INICIO,
    hora_fim_esperada: time = DEFAULT_HORA_FIM,
    tolerancia_horario_min: int = 0,
    data_inicio: Optional[date] = None,
    data_fim: Optional[date] = None,
) -> ResultadoAnaliseDetalhada:
    """
    Analisa detalhadamente as visitas de cada vendedor conforme regras de permanência,
    intervalo entre visitas, clientes não visitados e janela de atendimento.
    """
    gestores_disponiveis = sorted(g for g in df["gestor"].dropna().unique().tolist() if g)
    limite_inicio, limite_fim = _aplicar_tolerancia_horario(
        hora_inicio_esperada, hora_fim_esperada, tolerancia_horario_min
    )

    df_work = df.copy()
    if (data_inicio is not None or data_fim is not None) and "data_visita" in df_work.columns:
        if data_inicio is not None:
            df_work = df_work[df_work["data_visita"].notna() & (df_work["data_visita"] >= data_inicio)]
        if data_fim is not None:
            df_work = df_work[df_work["data_visita"].notna() & (df_work["data_visita"] <= data_fim)]
        if df_work.empty:
            raise ValueError("Nenhum registro encontrado para o período selecionado.")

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
                    if dur < min_visita_min:
                        analise.visitas_abaixo_min.append(visita)
                    elif dur > max_visita_min:
                        analise.visitas_acima_max.append(visita)
                    else:
                        analise.tempo_total_atendimento_min += dur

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
                if primeiro_dia and primeiro_dia.time() > limite_inicio:
                    analise.iniciou_fora_horario = True
                    analise.horarios_inicio_fora.append(primeiro_dia)

                com_fim_dia = [v for v in lista_dia if v.hora_fim is not None]
                if com_fim_dia:
                    ultimo_dia = max(com_fim_dia, key=lambda v: v.hora_fim).hora_fim  # type: ignore[arg-type]
                    if ultimo_dia and ultimo_dia.time() < limite_fim:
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
        tolerancia_horario_min=tolerancia_horario_min,
    )


# ---------------------------------------------------------------------------
# Gerador de Mensagens Personalizadas
# ---------------------------------------------------------------------------

def _juntar_itens_pt(itens: list[str]) -> str:
    if not itens:
        return ""
    if len(itens) == 1:
        return itens[0]
    if len(itens) == 2:
        return f"{itens[0]} e {itens[1]}"
    return ", ".join(itens[:-1]) + f" e {itens[-1]}"


def _gerar_mensagem_natural(
    analise: AnaliseVendedorDetalhe,
    incluir_horario_inicio: bool,
    incluir_horario_fim: bool,
    incluir_nao_visitados: bool,
    incluir_tempo_abaixo: bool,
    incluir_tempo_acima: bool,
    incluir_intervalos: bool,
    incluir_tempo_total: bool,
) -> list[str]:
    """Constrói frases mais fluidas, naturais e menos rigorosas no tom."""
    frases: list[str] = []

    faltas = analise.total_nao_realizadas
    clientes_txt = f"{faltas} {'cliente' if faltas == 1 else 'clientes'}"
    verbo_ficar = "ficou" if faltas == 1 else "ficaram"

    tem_inicio = incluir_horario_inicio and analise.iniciou_fora_horario
    tem_fim = incluir_horario_fim and analise.finalizou_antes_horario
    tem_faltas = incluir_nao_visitados and faltas > 0

    dt_ini = analise.horarios_inicio_fora[0] if analise.horarios_inicio_fora else analise.primeiro_inicio
    dt_fim = analise.horarios_fim_antes[-1] if analise.horarios_fim_antes else analise.ultimo_fim
    hora_ini = formatar_hora_br(dt_ini) if dt_ini else ""
    hora_fim = formatar_hora_br(dt_fim) if dt_fim else ""

    if tem_inicio and tem_fim:
        ini_part = f"por volta das {hora_ini}" if hora_ini else "mais tarde"
        fim_part = f"às {hora_fim}" if hora_fim else "mais cedo"
        sufixo = f", ficando {clientes_txt} sem atendimento." if tem_faltas else "."
        frases.append(f"Começou os atendimentos {ini_part} e encerrou {fim_part}{sufixo}")
    elif tem_inicio:
        hora_part = f" (às {hora_ini})" if hora_ini else ""
        if tem_faltas:
            hora_simples = f" às {hora_ini}" if hora_ini else " mais tarde"
            frases.append(f"Começou os atendimentos{hora_simples} e {verbo_ficar} {clientes_txt} sem visita.")
        else:
            frases.append(f"Começou os atendimentos um pouco mais tarde{hora_part}.")
    elif tem_fim:
        hora_part = f" (às {hora_fim})" if hora_fim else ""
        if tem_faltas:
            hora_simples = f" por volta das {hora_fim}" if hora_fim else " mais cedo"
            frases.append(f"Encerrou a rota{hora_simples}, ficando {clientes_txt} sem atendimento.")
        else:
            frases.append(f"Encerrou os atendimentos mais cedo{hora_part}.")
    elif tem_faltas:
        sufixo_pendente = "pendente" if faltas == 1 else "pendentes"
        frases.append(f"{verbo_ficar.capitalize()} {clientes_txt} {sufixo_pendente} de atendimento.")

    # Observações de duração e intervalos combinadas em uma frase natural
    obs: list[str] = []

    if incluir_tempo_abaixo and analise.visitas_abaixo_min:
        qtd = len(analise.visitas_abaixo_min)
        if qtd == 1:
            obs.append("1 visita com tempo mais curto")
        else:
            obs.append("algumas visitas com tempo de permanência mais curto")

    if incluir_tempo_acima and analise.visitas_acima_max:
        qtd = len(analise.visitas_acima_max)
        if qtd == 1:
            obs.append("1 visita com duração mais longa que o habitual")
        else:
            obs.append("algumas visitas com duração mais longa que o habitual")

    if incluir_intervalos and analise.intervalos_acima_max:
        iv_strs = [
            f"das {formatar_hora_br(iv.inicio)} às {formatar_hora_br(iv.fim)} ({formatar_duracao_br(iv.duracao_min)})"
            for iv in analise.intervalos_acima_max
        ]
        if len(iv_strs) == 1:
            obs.append(f"um intervalo maior entre visitas {iv_strs[0]}")
        else:
            obs.append(f"intervalos maiores entre visitas ({_juntar_itens_pt(iv_strs)})")

    if obs:
        texto_obs = _juntar_itens_pt(obs)
        if frases:
            frases.append(f"Além disso, teve {texto_obs}.")
        else:
            frases.append(f"Teve {texto_obs}.")

    if incluir_tempo_total and analise.total_realizadas > 0:
        total_fmt = formatar_duracao_br(analise.tempo_total_atendimento_min)
        frases.append(f"Tempo total em atendimento: {total_fmt}.")

    return frases


def _gerar_mensagem_direta(
    analise: AnaliseVendedorDetalhe,
    incluir_horario_inicio: bool,
    incluir_horario_fim: bool,
    incluir_nao_visitados: bool,
    incluir_tempo_abaixo: bool,
    incluir_tempo_acima: bool,
    incluir_intervalos: bool,
    incluir_tempo_total: bool,
) -> list[str]:
    """Constrói frases curtas e diretas mantendo tom respeitoso."""
    partes: list[str] = []
    faltas = analise.total_nao_realizadas
    texto_faltas = f"com {faltas} {'cliente' if faltas == 1 else 'clientes'} sem atendimento"
    usou_faltas = False

    if incluir_horario_inicio and analise.iniciou_fora_horario:
        dt_ini = analise.horarios_inicio_fora[0] if analise.horarios_inicio_fora else analise.primeiro_inicio
        hora_str = f" ({formatar_hora_br(dt_ini)})" if dt_ini else ""
        if incluir_nao_visitados and faltas > 0:
            partes.append(f"Iniciou os atendimentos após o horário previsto{hora_str}, {texto_faltas}.")
            usou_faltas = True
        else:
            partes.append(f"Iniciou os atendimentos após o horário previsto{hora_str}.")

    if incluir_horario_fim and analise.finalizou_antes_horario:
        dt_fim = analise.horarios_fim_antes[-1] if analise.horarios_fim_antes else analise.ultimo_fim
        hora_str = f" às {formatar_hora_br(dt_fim)}" if dt_fim else ""
        if incluir_nao_visitados and faltas > 0 and not usou_faltas:
            partes.append(f"Encerrou as visitas{hora_str}, {texto_faltas}.")
            usou_faltas = True
        else:
            partes.append(f"Encerrou as visitas{hora_str}.")

    if incluir_nao_visitados and faltas > 0 and not usou_faltas:
        partes.append(f"{'Ficou' if faltas == 1 else 'Ficaram'} {faltas} {'cliente' if faltas == 1 else 'clientes'} sem atendimento.")

    if incluir_tempo_abaixo and analise.visitas_abaixo_min:
        qtd = len(analise.visitas_abaixo_min)
        if qtd == 1:
            partes.append("1 visita com permanência abaixo do esperado.")
        else:
            partes.append("Algumas visitas com permanência abaixo do esperado.")

    if incluir_tempo_acima and analise.visitas_acima_max:
        qtd = len(analise.visitas_acima_max)
        if qtd == 1:
            partes.append("1 visita com permanência acima do previsto.")
        else:
            partes.append("Algumas visitas com permanência acima do previsto.")

    if incluir_intervalos and analise.intervalos_acima_max:
        iv_strs = [
            f"das {formatar_hora_br(iv.inicio)} às {formatar_hora_br(iv.fim)} — {formatar_duracao_br(iv.duracao_min)}"
            for iv in analise.intervalos_acima_max
        ]
        if len(iv_strs) == 1:
            partes.append(f"Intervalo entre visitas: {iv_strs[0]}.")
        else:
            partes.append(f"Intervalos entre visitas: {_juntar_itens_pt(iv_strs)}.")

    if incluir_tempo_total and analise.total_realizadas > 0:
        total_fmt = formatar_duracao_br(analise.tempo_total_atendimento_min)
        partes.append(f"Tempo em atendimento: {total_fmt}.")

    return partes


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
    tom: str = "natural",
) -> str:
    """
    Gera a mensagem personalizada para o vendedor.
    tom='natural' usa linguagem mais fluida e leve; tom='direto' usa formato mais objetivo.
    Retorna string vazia caso não haja nenhum item selecionado/aplicável.
    """
    nome = analise.primeiro_nome if usar_primeiro_nome else analise.vendedor.upper()

    if tom == "direto":
        partes = _gerar_mensagem_direta(
            analise,
            incluir_horario_inicio=incluir_horario_inicio,
            incluir_horario_fim=incluir_horario_fim,
            incluir_nao_visitados=incluir_nao_visitados,
            incluir_tempo_abaixo=incluir_tempo_abaixo,
            incluir_tempo_acima=incluir_tempo_acima,
            incluir_intervalos=incluir_intervalos,
            incluir_tempo_total=incluir_tempo_total,
        )
    else:
        partes = _gerar_mensagem_natural(
            analise,
            incluir_horario_inicio=incluir_horario_inicio,
            incluir_horario_fim=incluir_horario_fim,
            incluir_nao_visitados=incluir_nao_visitados,
            incluir_tempo_abaixo=incluir_tempo_abaixo,
            incluir_tempo_acima=incluir_tempo_acima,
            incluir_intervalos=incluir_intervalos,
            incluir_tempo_total=incluir_tempo_total,
        )

    if not partes:
        return ""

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


def gerar_excel_resumo_diario(
    df: pd.DataFrame,
    min_visita_min: int = DEFAULT_MIN_VISITA_MIN,
    max_visita_min: int = DEFAULT_MAX_VISITA_MIN,
    data_inicio: Optional[date] = None,
    data_fim: Optional[date] = None,
) -> bytes:
    """
    Gera planilha Excel (.xlsx) dia a dia com todos os coordenadores e vendedores,
    contendo: Data, Coordenador, Vendedor, Realizadas, 1º Início, Último Fim e Tempo em Atendimento.
    """
    from io import BytesIO

    df_work = df.copy()
    if (data_inicio is not None or data_fim is not None) and "data_visita" in df_work.columns:
        if data_inicio is not None:
            df_work = df_work[df_work["data_visita"].notna() & (df_work["data_visita"] >= data_inicio)]
        if data_fim is not None:
            df_work = df_work[df_work["data_visita"].notna() & (df_work["data_visita"] <= data_fim)]

    linhas: list[dict[str, object]] = []

    if not df_work.empty:
        df_work["_data_grp"] = df_work["data_visita"]
        for (dia, gestor, vendedor), grp in df_work.groupby(["_data_grp", "gestor", "vendedor"], dropna=False, sort=True):
            total = len(grp)
            realizadas_df = grp[grp["realizada"] == True]  # noqa: E712
            qtd_realizadas = len(realizadas_df)

            inicios = [
                dt.to_pydatetime() if hasattr(dt, "to_pydatetime") else dt
                for dt in realizadas_df["dt_inicio"]
                if pd.notna(dt)
            ]
            fins = [
                dt.to_pydatetime() if hasattr(dt, "to_pydatetime") else dt
                for dt in realizadas_df["dt_fim"]
                if pd.notna(dt)
            ]

            primeiro_ini = formatar_hora_br(min(inicios)) if inicios else "—"
            ultimo_fim = formatar_hora_br(max(fins)) if fins else "—"

            tempo_total_min = 0.0
            for dur in realizadas_df["duracao_min"]:
                if pd.notna(dur):
                    d_val = float(dur)
                    if min_visita_min <= d_val <= max_visita_min:
                        tempo_total_min += d_val

            data_str = dia.strftime("%d/%m/%Y") if hasattr(dia, "strftime") else "—"
            linhas.append({
                "Data": data_str,
                "Coordenador": str(gestor) if pd.notna(gestor) and str(gestor).strip() else "Sem Gestor",
                "Vendedor": str(vendedor),
                "Realizadas": f"{qtd_realizadas}/{total}",
                "1º Início": primeiro_ini,
                "Último Fim": ultimo_fim,
                "Tempo em Atendimento": timedelta(minutes=int(round(tempo_total_min))),
            })

    df_out = pd.DataFrame(
        linhas,
        columns=[
            "Data",
            "Coordenador",
            "Vendedor",
            "Realizadas",
            "1º Início",
            "Último Fim",
            "Tempo em Atendimento",
        ],
    )

    buffer = BytesIO()
    with pd.ExcelWriter(buffer, engine="openpyxl") as writer:
        df_out.to_excel(writer, index=False, sheet_name="Resumo Diário")
        ws = writer.sheets["Resumo Diário"]
        tempo_col_idx = list(df_out.columns).index("Tempo em Atendimento") + 1
        for row_idx in range(2, len(df_out) + 2):
            ws.cell(row=row_idx, column=tempo_col_idx).number_format = "[h]:mm"
        for col_idx, col_name in enumerate(df_out.columns, start=1):
            max_len = max(
                [len(str(col_name))] + [len(str(val)) for val in df_out[col_name].tolist()]
            )
            ws.column_dimensions[ws.cell(row=1, column=col_idx).column_letter].width = max_len + 4

    buffer.seek(0)
    return buffer.getvalue()
