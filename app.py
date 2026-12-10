import streamlit as st
import pandas as pd
import os
import html
from datetime import time
from io import BytesIO

import loader
import analyzer
import formatter
import image_generator
import insights as insights_module
import analysis_image_generator
import visit_detail_analyzer as vda
from config import FORMATO_PERIODO_EXEMPLO

# Configuração da página
st.set_page_config(
    page_title="Rote Assist",
    page_icon="📊",
    layout="wide",
    initial_sidebar_state="collapsed",
)


def _render_copy_button(text: str, label: str = "📋 Copiar Resumo", key: str = "copy_btn"):
    """Renderiza um botão com JavaScript nativo para cópia imediata no navegador (desktop/mobile)."""
    escaped_text = html.escape(text).replace("\n", "\\n").replace('"', '\\"').replace("'", "\\'")
    js_code = f"""
    <div style="margin: 8px 0;">
        <button id="{key}" onclick="copiarTexto_{key}()" style="
            background: linear-gradient(135deg, #2563eb 0%, #1d4ed8 100%);
            color: white;
            border: none;
            padding: 8px 18px;
            font-size: 14px;
            font-weight: 600;
            border-radius: 8px;
            cursor: pointer;
            box-shadow: 0 2px 4px rgba(0,0,0,0.12);
            transition: all 0.2s ease;
            font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif;
            display: inline-flex;
            align-items: center;
            gap: 6px;
        ">
            <span>{label}</span>
        </button>
        <span id="msg_{key}" style="
            color: #059669;
            font-weight: 600;
            font-size: 13px;
            margin-left: 10px;
            display: none;
            font-family: sans-serif;
        ">✔ Copiado com sucesso!</span>
    </div>
    <script>
        function copiarTexto_{key}() {{
            const texto = "{escaped_text}";
            if (navigator.clipboard && window.isSecureContext) {{
                navigator.clipboard.writeText(texto).then(() => mostrarFeedback_{key}()).catch(() => fallbackCopy_{key}(texto));
            }} else {{
                fallbackCopy_{key}(texto);
            }}
        }}
        function fallbackCopy_{key}(texto) {{
            const ta = document.createElement('textarea');
            ta.value = texto;
            ta.style.position = 'fixed';
            ta.style.left = '-9999px';
            document.body.appendChild(ta);
            ta.focus();
            ta.select();
            try {{
                document.execCommand('copy');
                mostrarFeedback_{key}();
            }} catch (e) {{
                alert('Pressione Ctrl+C para copiar.');
            }}
            document.body.removeChild(ta);
        }}
        function mostrarFeedback_{key}() {{
            const btn = document.getElementById('{key}');
            const msg = document.getElementById('msg_{key}');
            btn.style.background = '#059669';
            msg.style.display = 'inline';
            setTimeout(() => {{
                btn.style.background = 'linear-gradient(135deg, #2563eb 0%, #1d4ed8 100%)';
                msg.style.display = 'none';
            }}, 2500);
        }}
    </script>
    """
    st.components.v1.html(js_code, height=52)

# ---------------------------------------------------------------------------
# CSS global — tipografia e estilo dos cards da aba Análise
# ---------------------------------------------------------------------------
st.markdown("""
<style>
@import url('https://fonts.googleapis.com/css2?family=Inter:wght@400;600;700&display=swap');

html, body, [class*="css"] { font-family: 'Inter', sans-serif; }

.block-container {
    max-width: 1180px;
    padding-top: 2rem;
}

/* Oculta completamente a barra lateral nativa */
section[data-testid="stSidebar"],
[data-testid="collapsedControl"],
[data-testid="stSidebarCollapsedControl"] {
    display: none !important;
}

/* Cards do Hub de Módulos */
.hub-card {
    border: 1px solid rgba(148, 163, 184, 0.25);
    border-radius: 12px;
    padding: 16px 18px 12px;
    margin-bottom: 8px;
    background: rgba(30, 41, 59, 0.12);
}
.hub-card-title {
    font-size: 16px;
    font-weight: 700;
    margin-bottom: 6px;
}
.hub-card-desc {
    font-size: 13px;
    opacity: 0.8;
    line-height: 1.45;
    min-height: 38px;
}

/* Cards de pontos positivos / negativos / atenção */
.analise-card {
    border-radius: 10px;
    padding: 14px 16px;
    margin-bottom: 10px;
    border-left: 4px solid transparent;
}
.card-verde    { background: #052e1622; border-color: #22c55e; }
.card-vermelho { background: #450a0a22; border-color: #ef4444; }
.card-amarelo  { background: #1c140022; border-color: #f59e0b; }

.card-title {
    font-size: 14px;
    font-weight: 700;
    margin-bottom: 6px;
}
.card-list { margin: 0; padding-left: 16px; font-size: 13px; line-height: 1.7; }

/* Insight cards */
.insight-card {
    border-radius: 10px;
    padding: 14px 16px;
    margin-bottom: 10px;
    border-left: 4px solid transparent;
}
.insight-positivo { background: #052e1622; border-color: #22c55e; }
.insight-negativo { background: #450a0a22; border-color: #ef4444; }
.insight-atencao  { background: #1c140022; border-color: #f59e0b; }
.insight-neutro   { background: #1e293b22; border-color: #64748b; }

.insight-titulo  { font-size: 14px; font-weight: 700; margin-bottom: 4px; }
.insight-detalhe { font-size: 13px; opacity: 0.8; line-height: 1.5; }

/* Seção header dentro da aba */
.section-header {
    font-size: 13px;
    font-weight: 700;
    letter-spacing: 0.06em;
    text-transform: uppercase;
    opacity: 0.5;
    margin: 18px 0 8px;
}
</style>
""", unsafe_allow_html=True)


# ---------------------------------------------------------------------------
# Helpers de renderização
# ---------------------------------------------------------------------------

def _card(titulo: str, items: list[str], cor: str, icone: str) -> str:
    """Gera HTML de um card de ponto positivo/negativo."""
    lista = "".join(f"<li>{i}</li>" for i in items)
    return f"""
    <div class="analise-card card-{cor}">
        <div class="card-title">{icone} {titulo}</div>
        <ul class="card-list">{lista}</ul>
    </div>"""


def _insight_card(ins: dict) -> str:
    return f"""
    <div class="insight-card insight-{ins['tipo']}">
        <div class="insight-titulo">{ins['icone']} {ins['titulo']}</div>
        <div class="insight-detalhe">{ins['detalhe']}</div>
    </div>"""


def _render_pontos_positivos(resultado) -> None:
    """Renderiza todos os cards de pontos positivos."""
    from loader import minutes_to_time_str

    algum = False

    if resultado.acima_aderencia:
        algum = True
        items = [f"<b>{vm.nome}</b> — {int(vm.valor)}%" for vm in resultado.acima_aderencia]
        st.markdown(
            _card(
                f"Aderência acima da média da equipe ({int(resultado.media_aderencia)}%)",
                items, "verde", "✅"
            ),
            unsafe_allow_html=True,
        )

    if resultado.abaixo_checkin:
        algum = True
        media_ci_str = minutes_to_time_str(resultado.media_checkin_min)
        items = [f"<b>{vm.nome}</b> — {vm.valor}" for vm in resultado.abaixo_checkin]
        st.markdown(
            _card(f"Check-in pontual (antes de {media_ci_str})", items, "verde", "⏰"),
            unsafe_allow_html=True,
        )

    if resultado.acima_checkout:
        algum = True
        media_co_str = minutes_to_time_str(resultado.media_checkout_min)
        items = [f"<b>{vm.nome}</b> — {vm.valor}" for vm in resultado.acima_checkout]
        st.markdown(
            _card(f"Check-out tardio positivo (depois de {media_co_str})", items, "verde", "🏁"),
            unsafe_allow_html=True,
        )

    if resultado.acima_tempo:
        algum = True
        items = [f"<b>{vm.nome}</b> — {int(vm.valor)} min" for vm in resultado.acima_tempo]
        st.markdown(
            _card(
                f"Bom tempo de permanência no cliente (≥ {int(resultado.limiar_tempo)} min)",
                items, "verde", "🕐"
            ),
            unsafe_allow_html=True,
        )

    if resultado.sem_faltas:
        algum = True
        items = [f"<b>{nome}</b>" for nome in resultado.sem_faltas]
        st.markdown(
            _card("Zero visitas não realizadas — cumpriram 100% das visitas", items, "verde", "🎯"),
            unsafe_allow_html=True,
        )

    if not algum:
        st.info("Nenhum ponto positivo de destaque identificado neste período.")


def _render_pontos_negativos(resultado) -> None:
    """Renderiza todos os cards de pontos negativos/atenção."""
    from loader import minutes_to_time_str

    algum = False

    if resultado.abaixo_aderencia:
        algum = True
        items = [f"<b>{vm.nome}</b> — {int(vm.valor)}%" for vm in resultado.abaixo_aderencia]
        st.markdown(
            _card(
                f"Aderência abaixo da média da equipe ({int(resultado.media_aderencia)}%)",
                items, "vermelho", "🔻"
            ),
            unsafe_allow_html=True,
        )

    if resultado.acima_checkin:
        algum = True
        media_ci_str = minutes_to_time_str(resultado.media_checkin_min)
        items = [f"<b>{vm.nome}</b> — {vm.valor}" for vm in resultado.acima_checkin]
        st.markdown(
            _card(f"Check-in tardio (depois de {media_ci_str})", items, "vermelho", "📤"),
            unsafe_allow_html=True,
        )

    if resultado.abaixo_checkout:
        algum = True
        media_co_str = minutes_to_time_str(resultado.media_checkout_min)
        items = [f"<b>{vm.nome}</b> — {vm.valor}" for vm in resultado.abaixo_checkout]
        st.markdown(
            _card(f"Check-out antecipado (antes de {media_co_str})", items, "vermelho", "📥"),
            unsafe_allow_html=True,
        )

    if resultado.abaixo_tempo:
        algum = True
        items = [f"<b>{vm.nome}</b> — {int(vm.valor)} min" for vm in resultado.abaixo_tempo]
        st.markdown(
            _card(
                f"Tempo insuficiente no cliente (< {int(resultado.limiar_tempo)} min)",
                items, "vermelho", "⏳"
            ),
            unsafe_allow_html=True,
        )

    if resultado.nao_realizadas:
        algum = True
        items = [f"<b>{vm.nome}</b> — {vm.valor} visita(s)" for vm in resultado.nao_realizadas]
        st.markdown(
            _card("Visitas não realizadas", items, "vermelho", "❌"),
            unsafe_allow_html=True,
        )

    if resultado.somente_remota:
        algum = True
        items = [f"<b>{nome}</b>" for nome in resultado.somente_remota]
        st.markdown(
            _card("Apenas visitas remotas — ponto crítico de atenção", items, "amarelo", "⚠️"),
            unsafe_allow_html=True,
        )

    if resultado.nao_realizou_visitas:
        algum = True
        items = [f"<b>{nome}</b>" for nome in resultado.nao_realizou_visitas]
        st.markdown(
            _card("Não realizou visitas (Aderência 0%)", items, "vermelho", "🚫"),
            unsafe_allow_html=True,
        )

    if resultado.visitas_canceladas:
        algum = True
        items = [f"<b>{nome}</b>" for nome in resultado.visitas_canceladas]
        st.markdown(
            _card("Visitas inativadas (Aderência ausente / cancelada)", items, "amarelo", "🗑️"),
            unsafe_allow_html=True,
        )

    if not algum:
        st.success("Nenhum ponto negativo identificado neste período. 🎉")


def _render_ranking(resultado) -> None:
    """Renderiza os gráficos de ranking usando Streamlit nativo."""
    if resultado.ranking_aderencia:
        st.markdown('<p class="section-header">📊 Ranking de Aderência à Rota</p>', unsafe_allow_html=True)
        df_rank = pd.DataFrame(
            [(v.nome, v.aderencia) for v in resultado.ranking_aderencia],
            columns=["Vendedor", "Aderência (%)"],
        ).set_index("Vendedor")
        st.bar_chart(df_rank, color="#6366f1", use_container_width=True)

    if resultado.ranking_nao_realizadas:
        st.markdown('<p class="section-header">❌ Ranking de Visitas Não Realizadas</p>', unsafe_allow_html=True)
        # Filtra somente quem tem faltas para o gráfico ficar mais legível
        df_nr = pd.DataFrame(
            [(v.nome, int(v.valor)) for v in resultado.ranking_nao_realizadas if int(v.valor) > 0],
            columns=["Vendedor", "Não Realizadas"],
        )
        if not df_nr.empty:
            df_nr = df_nr.set_index("Vendedor")
            st.bar_chart(df_nr, color="#ef4444", use_container_width=True)
        else:
            st.success("Nenhuma visita não realizada! 🎯")

    if resultado.comparativo_pres_rem:
        st.markdown('<p class="section-header">🏢 Comparativo Presencial vs. Remoto por Vendedor</p>', unsafe_allow_html=True)
        df_comp = pd.DataFrame(
            [
                {
                    "Vendedor": v.nome,
                    "Presencial": v.visitas_pres,
                    "Remoto": v.visitas_rem,
                    "Não Realizada": v.visitas_nao,
                }
                for v in resultado.comparativo_pres_rem
            ]
        ).set_index("Vendedor")
        st.bar_chart(df_comp, color=["#22c55e", "#3b82f6", "#ef4444"], use_container_width=True)


def _render_busca_vendedor(df_filtrado: pd.DataFrame, resultado) -> None:
    """Permite ao gestor buscar e consultar o scorecard detalhado de um vendedor específico."""
    if df_filtrado.empty:
        return

    st.markdown("---")
    st.markdown('<p class="section-header">🔎 Consulta Individual por Vendedor</p>', unsafe_allow_html=True)
    vendedores = sorted(df_filtrado["vendedor"].dropna().unique().tolist())
    vendedor_sel = st.selectbox(
        "Selecione um vendedor para detalhamento:",
        options=["(Selecione um vendedor)"] + vendedores,
        key="busca_vendedor_select",
    )
    if vendedor_sel and vendedor_sel != "(Selecione um vendedor)":
        sub_df = df_filtrado[df_filtrado["vendedor"] == vendedor_sel]
        if not sub_df.empty:
            row = sub_df.iloc[0]
            col1, col2, col3, col4 = st.columns(4)
            with col1:
                aderencia_str = f"{int(row['aderencia'])}%" if pd.notna(row['aderencia']) else "N/A (Cancelada)"
                st.metric("Aderência à Rota", aderencia_str)
            with col2:
                st.metric("Média Check-in", str(row["checkin"]) if pd.notna(row["checkin"]) else "—")
            with col3:
                st.metric("Média Check-out", str(row["checkout"]) if pd.notna(row["checkout"]) else "—")
            with col4:
                st.metric("Faltas", int(row["visitas_nao"]))

            col5, col6, col7, col8 = st.columns(4)
            with col5:
                st.metric("Visitas Previstas", int(row["visitas_prev"]))
            with col6:
                st.metric("Visitas Realizadas", int(row["visitas_real"]))
            with col7:
                st.metric("Presenciais", int(row["visitas_pres"]))
            with col8:
                st.metric("Remotas", int(row["visitas_rem"]))


# ---------------------------------------------------------------------------
# Aba 4 — Detalhe de Visitas (Drop, Use & No Save)
# ---------------------------------------------------------------------------

def _render_tab_detalhe_visitas() -> None:
    """Renderiza a aba de análise detalhada por visita sem salvar arquivos em disco."""
    st.markdown("### 🔬 Análise Detalhada de Visitas")
    st.caption(
        "Solte a planilha detalhada por tarefa (uso em memória, sem salvamento). "
        "Colunas esperadas: ID_VISITA, COD_CLIENTE, Status Visita, Gestor Atualizado, "
        "Nome Vendedor, Hora_Inicio_Tarefa, Hora_Final_Tarefa, Tempo em Visita."
    )

    detalhe_file = st.file_uploader(
        "Arraste e solte a planilha detalhada (.xlsx, .csv)",
        type=["xlsx", "xls", "xlsm", "csv"],
        key="uploader_visitas_detalhe",
    )

    if detalhe_file is None:
        st.info("⬆️ Faça o upload da planilha detalhada acima para iniciar a análise.")
        return

    try:
        df_det = vda.load_visitas_detalhe(detalhe_file)
    except Exception as e:
        st.error(f"Erro ao carregar a planilha detalhada: {e}")
        return

    if df_det.empty:
        st.warning("A planilha carregada não possui registros válidos.")
        return

    st.success(f"✔ Planilha carregada em memória ({len(df_det)} registros).")

    # Parâmetros ajustáveis pelo usuário
    with st.expander("⚙️ Parâmetros da Análise Detalhada", expanded=True):
        c1, c2, c3 = st.columns(3)
        with c1:
            hora_inicio_esp = st.time_input(
                "Horário inicial esperado (1ª tarefa):",
                value=vda.DEFAULT_HORA_INICIO,
                key="det_hora_inicio",
            )
            min_visita_min = int(st.number_input(
                "Tempo mínimo por visita (min):",
                min_value=1,
                max_value=120,
                value=vda.DEFAULT_MIN_VISITA_MIN,
                step=1,
                key="det_min_visita",
            ))
        with c2:
            hora_fim_esp = st.time_input(
                "Horário final esperado (última tarefa):",
                value=vda.DEFAULT_HORA_FIM,
                key="det_hora_fim",
            )
            max_visita_min = int(st.number_input(
                "Tempo máximo por visita (min):",
                min_value=10,
                max_value=600,
                value=vda.DEFAULT_MAX_VISITA_MIN,
                step=5,
                help="Padrão: 120 min (2 horas).",
                key="det_max_visita",
            ))
        with c3:
            gestores_det = sorted(g for g in df_det["gestor"].dropna().unique().tolist() if g)
            gestor_det_sel = st.selectbox(
                "Coordenador:",
                options=["Todos"] + gestores_det,
                key="det_gestor_sel",
            )
            max_intervalo_min = int(st.number_input(
                "Intervalo máximo entre visitas (min):",
                min_value=5,
                max_value=240,
                value=vda.DEFAULT_MAX_INTERVALO_MIN,
                step=5,
                key="det_max_intervalo",
            ))

        c_tol, c_per = st.columns(2)
        with c_tol:
            tolerancia_horario_min = int(st.number_input(
                "Tolerância para início/fim (min):",
                min_value=0,
                max_value=60,
                value=vda.DEFAULT_TOLERANCIA_HORARIO_MIN,
                step=5,
                help="Margem de tolerância antes de sinalizar atraso no início ou encerramento antecipado.",
                key="det_tolerancia_horario",
            ))

        with c_per:
            datas_disp = sorted(d for d in df_det["data_visita"].dropna().unique().tolist())
            data_ini_filtro = None
            data_fim_filtro = None
            if datas_disp:
                min_d, max_d = datas_disp[0], datas_disp[-1]
                periodo_sel = st.date_input(
                    "Período da análise (Início e Fim):",
                    value=(min_d, max_d),
                    min_value=min_d,
                    max_value=max_d,
                    format="DD/MM/YYYY",
                    key="det_periodo_datas",
                )
                if isinstance(periodo_sel, (tuple, list)):
                    if len(periodo_sel) == 2:
                        data_ini_filtro, data_fim_filtro = periodo_sel[0], periodo_sel[1]
                    elif len(periodo_sel) == 1:
                        data_ini_filtro = data_fim_filtro = periodo_sel[0]
                elif periodo_sel is not None:
                    data_ini_filtro = data_fim_filtro = periodo_sel

    gestor_det_filtro = None if gestor_det_sel == "Todos" else gestor_det_sel

    try:
        resultado = vda.analisar_visitas_detalhe(
            df_det,
            gestor=gestor_det_filtro,
            min_visita_min=min_visita_min,
            max_visita_min=max_visita_min,
            max_intervalo_min=max_intervalo_min,
            hora_inicio_esperada=hora_inicio_esp,
            hora_fim_esperada=hora_fim_esp,
            tolerancia_horario_min=tolerancia_horario_min,
            data_inicio=data_ini_filtro,
            data_fim=data_fim_filtro,
        )
    except ValueError as e:
        st.error(f"Erro na análise: {e}")
        return

    # KPIs gerais
    vendedores_com_ocorrencia = [v for v in resultado.vendedores if v.tem_ocorrencia]
    k1, k2, k3, k4 = st.columns(4)
    k1.metric("Vendedores", resultado.total_vendedores)
    k2.metric("Visitas Realizadas", f"{resultado.total_realizadas}/{resultado.total_visitas}")
    k3.metric("Clientes Não Visitados", resultado.total_nao_realizadas)
    k4.metric("Com Ocorrências", len(vendedores_com_ocorrencia))

    excel_bytes = vda.gerar_excel_resumo_diario(
        df_det,
        min_visita_min=min_visita_min,
        max_visita_min=max_visita_min,
        data_inicio=data_ini_filtro,
        data_fim=data_fim_filtro,
    )
    st.download_button(
        label="📥 Baixar Resumo Diário (.xlsx)",
        data=excel_bytes,
        file_name="resumo_diario_vendedores.xlsx",
        mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        key="dl_excel_resumo_diario",
    )

    st.markdown("---")
    st.markdown('<p class="section-header">🔎 Detalhamento por Vendedor</p>', unsafe_allow_html=True)

    gestores_detalhe = sorted({v.gestor for v in resultado.vendedores if v.gestor})
    coord_det_sel = st.selectbox(
        "Selecione o Coordenador para visualizar os detalhes:",
        options=["(Selecione um coordenador)"] + gestores_detalhe + ["Todos"],
        key="det_coord_detalhamento",
    )

    if coord_det_sel == "(Selecione um coordenador)":
        st.info("👆 Selecione um coordenador acima para exibir o detalhamento por vendedor.")
    else:
        vendedores_coord = (
            resultado.vendedores
            if coord_det_sel == "Todos"
            else [v for v in resultado.vendedores if v.gestor == coord_det_sel]
        )

        filtro_exibicao = st.radio(
            "Exibir vendedores:",
            options=["Somente com ocorrências", "Todos"],
            horizontal=True,
            key="det_filtro_exibicao",
        )
        lista_exibir = (
            [v for v in vendedores_coord if v.tem_ocorrencia]
            if filtro_exibicao == "Somente com ocorrências"
            else vendedores_coord
        )

        if not lista_exibir:
            st.success("Nenhuma ocorrência encontrada dentro dos parâmetros configurados! 🎉")
        else:
            for v in lista_exibir:
                badges: list[str] = []
                if v.iniciou_fora_horario:
                    badges.append("⏰ Início fora")
                if v.finalizou_antes_horario:
                    badges.append("🏁 Fim antecipado")
                if v.total_nao_realizadas > 0:
                    badges.append(f"❌ {v.total_nao_realizadas} não visitado(s)")
                if v.visitas_abaixo_min:
                    badges.append(f"⏳ {len(v.visitas_abaixo_min)} curta(s)")
                if v.visitas_acima_max:
                    badges.append(f"⏱️ {len(v.visitas_acima_max)} > {vda.formatar_duracao_br(max_visita_min)}")
                if v.intervalos_acima_max:
                    badges.append(f"⏸️ {len(v.intervalos_acima_max)} intervalo(s)")

                titulo_exp = f"**{v.vendedor}** ({v.gestor or 'Sem Gestor'})"
                if badges:
                    titulo_exp += " — " + " · ".join(badges)
                else:
                    titulo_exp += " — ✅ Sem ocorrências"

                with st.expander(titulo_exp, expanded=False):
                    m1, m2, m3, m4 = st.columns(4)
                    m1.metric("Realizadas", f"{v.total_realizadas}/{v.total_visitas}")
                    m2.metric("1º Início", vda.formatar_hora_br(v.primeiro_inicio) if v.primeiro_inicio else "—")
                    m3.metric("Último Fim", vda.formatar_hora_br(v.ultimo_fim) if v.ultimo_fim else "—")
                    m4.metric("Tempo em Atendimento", vda.formatar_duracao_br(v.tempo_total_atendimento_min))

                    if v.clientes_nao_visitados:
                        st.warning(
                            f"**Clientes não visitados ({v.total_nao_realizadas}):** "
                            + ", ".join(v.clientes_nao_visitados)
                        )

                    if v.visitas_abaixo_min:
                        itens_curtas = [
                            f"`{vis.cod_cliente}` ({vda.formatar_duracao_br(vis.duracao_min or 0)}"
                            + (f" · {vda.formatar_hora_br(vis.hora_inicio)}" if vis.hora_inicio else "")
                            + ")"
                            for vis in v.visitas_abaixo_min
                        ]
                        st.error(
                            f"**Visitas abaixo de {min_visita_min}min ({len(v.visitas_abaixo_min)}):** "
                            + ", ".join(itens_curtas)
                        )

                    if v.visitas_acima_max:
                        itens_longas = [
                            f"`{vis.cod_cliente}` ({vda.formatar_duracao_br(vis.duracao_min or 0)}"
                            + (f" · {vda.formatar_hora_br(vis.hora_inicio)}" if vis.hora_inicio else "")
                            + ")"
                            for vis in v.visitas_acima_max
                        ]
                        st.warning(
                            f"**Visitas acima de {vda.formatar_duracao_br(max_visita_min)} ({len(v.visitas_acima_max)}):** "
                            + ", ".join(itens_longas)
                        )

                    if v.intervalos_acima_max:
                        linhas_iv = [
                            f"- Das **{vda.formatar_hora_br(iv.inicio)}** às **{vda.formatar_hora_br(iv.fim)}** "
                            f"— **{vda.formatar_duracao_br(iv.duracao_min)}** "
                            f"(`{iv.cliente_anterior}` → `{iv.cliente_proximo}`)"
                            for iv in v.intervalos_acima_max
                        ]
                        st.info(f"**Intervalos acima de {max_intervalo_min}min:**\n" + "\n".join(linhas_iv))

    # -----------------------------------------------------------------------
    # Campo personalizado para copiar vendedores
    # -----------------------------------------------------------------------
    st.markdown("---")
    st.markdown("### 📋 Mensagens Personalizadas dos Vendedores")
    st.caption("Personalize os critérios e selecione quais vendedores deseja incluir no texto final para copiar.")

    opt1, opt2 = st.columns(2)
    with opt1:
        formato_nome = st.radio(
            "Formato do nome:",
            options=["Primeiro nome (ex: ALVARO)", "Nome completo curto (ex: ALVARO SILVA)"],
            index=0,
            key="det_formato_nome",
        )
        usar_primeiro_nome = formato_nome.startswith("Primeiro nome")

        tom_sel = st.radio(
            "Tom das mensagens:",
            options=["Natural e leve", "Direto ao ponto"],
            index=0,
            horizontal=True,
            key="det_tom_msg",
        )
        tom_msg = "natural" if tom_sel == "Natural e leve" else "direto"

        inc_horario_ini = st.checkbox("Início fora do horário", value=True, key="det_inc_ini")
        inc_horario_fim = st.checkbox("Finalização antecipada", value=True, key="det_inc_fim")
        inc_nao_visitados = st.checkbox("Clientes sem atendimento", value=True, key="det_inc_nao")

    with opt2:
        inc_tempo_abaixo = st.checkbox(f"Visitas < {min_visita_min}min", value=True, key="det_inc_curtas")
        inc_tempo_acima = st.checkbox(f"Visitas > {vda.formatar_duracao_br(max_visita_min)}", value=True, key="det_inc_longas")
        inc_intervalos = st.checkbox(f"Intervalos > {max_intervalo_min}min", value=True, key="det_inc_iv")
        inc_tempo_total = st.checkbox("Incluir Tempo em atendimento total", value=False, key="det_inc_total")

    gestores_msg = sorted({v.gestor for v in resultado.vendedores if v.gestor})
    coord_msg_sel = st.selectbox(
        "Filtrar por Coordenador:",
        options=["Todos"] + gestores_msg,
        key="det_coord_msg",
    )

    if coord_msg_sel == "Todos":
        vendedores_pool_msg = resultado.vendedores
    else:
        vendedores_pool_msg = [v for v in resultado.vendedores if v.gestor == coord_msg_sel]

    opcoes_vendedores = [v.vendedor for v in vendedores_pool_msg]
    default_vendedores = [v.vendedor for v in vendedores_pool_msg if v.tem_ocorrencia] or opcoes_vendedores

    chave_pool = (
        getattr(detalhe_file, "name", ""),
        gestor_det_sel,
        coord_msg_sel,
        tuple(opcoes_vendedores),
    )
    if st.session_state.get("det_msg_pool_sig") != chave_pool:
        st.session_state["det_msg_pool_sig"] = chave_pool
        st.session_state["det_vendedores_msg"] = default_vendedores

    vendedores_selecionados = st.multiselect(
        "Selecione os vendedores para incluir na mensagem:",
        options=opcoes_vendedores,
        key="det_vendedores_msg",
    )

    vendedores_filtrados_msg = [v for v in vendedores_pool_msg if v.vendedor in vendedores_selecionados]

    texto_gerado = vda.gerar_mensagens_lote(
        vendedores_filtrados_msg,
        usar_primeiro_nome=usar_primeiro_nome,
        incluir_horario_inicio=inc_horario_ini,
        incluir_horario_fim=inc_horario_fim,
        incluir_nao_visitados=inc_nao_visitados,
        incluir_tempo_abaixo=inc_tempo_abaixo,
        incluir_tempo_acima=inc_tempo_acima,
        incluir_intervalos=inc_intervalos,
        incluir_tempo_total=inc_tempo_total,
        tom=tom_msg,
    )

    # Atualiza o campo editável automaticamente sempre que os parâmetros ou seleção mudarem
    assinatura = (
        getattr(detalhe_file, "name", ""),
        gestor_det_sel,
        coord_msg_sel,
        min_visita_min,
        max_visita_min,
        max_intervalo_min,
        tolerancia_horario_min,
        str(data_ini_filtro),
        str(data_fim_filtro),
        str(hora_inicio_esp),
        str(hora_fim_esp),
        usar_primeiro_nome,
        tom_msg,
        inc_horario_ini,
        inc_horario_fim,
        inc_nao_visitados,
        inc_tempo_abaixo,
        inc_tempo_acima,
        inc_intervalos,
        inc_tempo_total,
        tuple(vendedores_selecionados),
    )
    if st.session_state.get("det_msg_assinatura") != assinatura:
        st.session_state["det_msg_assinatura"] = assinatura
        st.session_state["det_msg_texto_editavel"] = texto_gerado

    texto_final = st.text_area(
        "✏️ Edite ou revise as mensagens antes de copiar:",
        height=220,
        key="det_msg_texto_editavel",
        placeholder="Nenhuma mensagem gerada com os filtros selecionados.",
    )

    if texto_final.strip():
        _render_copy_button(texto_final, label="📋 Copiar Vendedores Personalizados", key="copy_btn_detalhe")
        st.download_button(
            label="📄 Baixar Mensagens (.txt)",
            data=texto_final,
            file_name="mensagens_visitas_detalhadas.txt",
            mime="text/plain",
            key="dl_txt_detalhe",
        )


# ---------------------------------------------------------------------------
# Helpers compartilhados dos módulos consolidados
# ---------------------------------------------------------------------------

def _render_upload_e_filtros_consolidado(modulo_key: str) -> tuple[pd.DataFrame, str | None, str] | None:
    """Renderiza Drag & Drop e filtros de Coordenador/Período dentro do módulo selecionado."""
    uploaded_file = st.file_uploader(
        "Arraste e solte sua planilha consolidada (.xlsx, .csv)",
        type=["xlsx", "csv"],
        key=f"uploader_{modulo_key}",
    )

    if uploaded_file is None:
        st.info("⬆️ Faça o upload da planilha consolidada acima para continuar.")
        return None

    try:
        df = loader.load(uploaded_file)
    except Exception as e:
        st.error(f"Erro ao carregar a planilha: {e}")
        return None

    st.success("✔ Arquivo carregado com sucesso!")

    with st.expander("📋 Dados Carregados (Pré-visualização)"):
        st.dataframe(df, use_container_width=True)

    col1, col2 = st.columns(2)
    with col1:
        gestores_disponiveis = sorted(df["gestor"].dropna().unique().tolist())
        opcoes_gestor = ["Todos"] + gestores_disponiveis
        gestor_selecionado = st.selectbox(
            "Selecione o Coordenador:",
            opcoes_gestor,
            key=f"gestor_{modulo_key}",
        )

    with col2:
        datas = st.date_input(
            "Período do relatório (Início e Fim):",
            value=(),
            format="DD/MM/YYYY",
            key=f"datas_{modulo_key}",
        )

        periodo = ""
        if isinstance(datas, (tuple, list)):
            if len(datas) == 2:
                inicio, fim = datas
                if inicio.month == fim.month and inicio.year == fim.year:
                    periodo = f"{inicio.day:02d} a {fim.day:02d}/{fim.month:02d}"
                else:
                    periodo = f"{inicio.day:02d}/{inicio.month:02d} a {fim.day:02d}/{fim.month:02d}"
            elif len(datas) == 1:
                periodo = f"{datas[0].day:02d}/{datas[0].month:02d}"

    gestor_filtro = None if gestor_selecionado == "Todos" else gestor_selecionado
    return df, gestor_filtro, periodo


def _render_modulo_resumo_anterior() -> None:
    st.markdown("### 📤 Resumo dia anterior")
    st.caption("Gera resumo pronto para compartilhamento comparando a equipe com as médias do período.")

    dados = _render_upload_e_filtros_consolidado("resumo_anterior")
    if dados is None:
        return
    df, gestor_filtro, periodo = dados

    if st.button("Gerar Resumo", type="primary", key="btn_resumo_anterior"):
        if not periodo:
            st.warning("Por favor, preencha o período do relatório.")
            return
        with st.spinner("Analisando dados..."):
            try:
                resultado = analyzer.analisar(df, periodo, gestor=gestor_filtro)
                resumo = formatter.gerar_resumo(resultado)

                st.subheader("✅ Resumo Gerado")
                _render_copy_button(resumo, label="📋 Copiar Resumo (Dia Anterior)", key="copy_btn_anterior")
                st.code(resumo, language="markdown")

                st.markdown("---")
                st.markdown("### Exportar Resumo")
                col_btn1, col_btn2 = st.columns(2)
                with col_btn1:
                    st.download_button(
                        label="📄 Baixar como .txt",
                        data=resumo,
                        file_name="resumo_visitas.txt",
                        mime="text/plain",
                        key="dl_txt_anterior",
                    )
                with col_btn2:
                    with st.spinner("Gerando Imagem Premium..."):
                        try:
                            img_bytes = image_generator.gerar_imagem_html(resultado, tipo="anterior")
                        except Exception:
                            st.warning("Não foi possível gerar a imagem premium neste ambiente. Você pode baixar o resumo como .txt.")
                            img_bytes = None
                    if img_bytes:
                        st.download_button(
                            label="🖼️ Baixar como Imagem (.png)",
                            data=img_bytes,
                            file_name="resumo_visitas.png",
                            mime="image/png",
                            key="dl_img_anterior",
                        )
            except ValueError as e:
                st.error(f"Erro na análise: {e}")


def _render_modulo_resumo_atual() -> None:
    st.markdown("### 📤 Resumo dia atual")
    st.caption("Acompanhamento do dia em andamento com horários de corte configuráveis.")

    with st.expander("⚙️ Parâmetros do Dia Atual", expanded=True):
        hora_corte_ci = st.time_input(
            "⏰ Limite Check-in:",
            value=time(9, 0),
            help="Check-ins realizados após este horário serão apontados nos resumos.",
            key="atual_limite_ci",
        )
        limiar_ci_min = hora_corte_ci.hour * 60 + hora_corte_ci.minute
        st.caption(f"Corte Check-in: **{hora_corte_ci.strftime('%Hh%M')}**")

    dados = _render_upload_e_filtros_consolidado("resumo_atual")
    if dados is None:
        return
    df, gestor_filtro, periodo = dados

    if st.button("Gerar Resumo", type="primary", key="btn_resumo_atual"):
        if not periodo:
            st.warning("Por favor, preencha o período do relatório.")
            return
        with st.spinner("Analisando dados..."):
            try:
                resultado = analyzer.analisar(
                    df,
                    periodo,
                    gestor=gestor_filtro,
                    limiar_checkin_fixo_min=limiar_ci_min,
                )
                resumo = formatter.gerar_resumo_atual(resultado)

                st.subheader("✅ Resumo Gerado")
                _render_copy_button(resumo, label="📋 Copiar Resumo (Dia Atual)", key="copy_btn_atual")
                st.code(resumo, language="markdown")

                st.markdown("---")
                st.markdown("### Exportar Resumo")
                col_btn1, col_btn2 = st.columns(2)
                with col_btn1:
                    st.download_button(
                        label="📄 Baixar como .txt",
                        data=resumo,
                        file_name="resumo_visitas_atual.txt",
                        mime="text/plain",
                        key="dl_txt_atual",
                    )
                with col_btn2:
                    with st.spinner("Gerando Imagem Premium..."):
                        try:
                            img_bytes = image_generator.gerar_imagem_html(resultado, tipo="atual")
                        except Exception:
                            st.warning("Não foi possível gerar a imagem premium neste ambiente. Você pode baixar o resumo como .txt.")
                            img_bytes = None
                    if img_bytes:
                        st.download_button(
                            label="🖼️ Baixar como Imagem (.png)",
                            data=img_bytes,
                            file_name="resumo_visitas_atual.png",
                            mime="image/png",
                            key="dl_img_atual",
                        )
            except ValueError as e:
                st.error(f"Erro na análise: {e}")


def _render_modulo_analise() -> None:
    st.markdown("### 🔍 Análise Criteriosa")
    st.caption("Diagnóstico completo com pontos positivos, negativos, rankings, consulta individual, insights e exportação.")

    dados = _render_upload_e_filtros_consolidado("analise")
    if dados is None:
        return
    df, gestor_filtro, periodo = dados

    if st.button("🔍 Gerar Análise Criteriosa", type="primary", key="btn_analise"):
        if not periodo:
            st.warning("Por favor, preencha o período do relatório.")
            return

        with st.spinner("Realizando análise criteriosa..."):
            try:
                resultado = analyzer.analisar(df, periodo, gestor=gestor_filtro)
            except ValueError as e:
                st.error(f"Erro na análise: {e}")
                return

        nome_gestor = resultado.gestor_selecionado or "Geral"
        st.subheader(f"🔍 Análise Criteriosa — {nome_gestor}")
        st.caption(f"Período: {resultado.periodo} · {resultado.total_vendedores} vendedor(es) analisado(s)")

        st.markdown('<p class="section-header">🟢 Pontos Positivos</p>', unsafe_allow_html=True)
        _render_pontos_positivos(resultado)

        st.markdown("---")
        st.markdown('<p class="section-header">🔴 Pontos de Atenção / Negativos</p>', unsafe_allow_html=True)
        _render_pontos_negativos(resultado)

        st.markdown("---")
        _render_ranking(resultado)

        df_filtrado_gestor = df if gestor_filtro is None else df[df["gestor"].str.lower() == gestor_filtro.lower()]
        _render_busca_vendedor(df_filtrado_gestor, resultado)

        st.markdown("---")
        st.markdown('<p class="section-header">💡 Insights para Tomada de Decisão</p>', unsafe_allow_html=True)
        lista_insights = insights_module.gerar_insights(resultado)
        for ins in lista_insights:
            st.markdown(_insight_card(ins), unsafe_allow_html=True)

        st.markdown("---")
        st.markdown("### 📥 Exportar Análise")
        col_exp1, col_exp2 = st.columns(2)
        with col_exp1:
            with st.spinner("Gerando imagem da análise..."):
                try:
                    img_analise = analysis_image_generator.gerar_imagem_analise(resultado)
                except Exception:
                    st.warning("Não foi possível gerar a imagem da análise neste ambiente. Tente baixar o PDF ou o resumo em texto.")
                    img_analise = None
            if img_analise:
                st.download_button(
                    label="🖼️ Baixar Análise como Imagem (.png)",
                    data=img_analise,
                    file_name="analise_criteriosa.png",
                    mime="image/png",
                    key="dl_analise_img",
                )
        with col_exp2:
            with st.spinner("Gerando PDF..."):
                pdf_bytes = _gerar_pdf_analise(resultado, lista_insights)
            st.download_button(
                label="📄 Baixar Análise como PDF",
                data=pdf_bytes,
                file_name="analise_criteriosa.pdf",
                mime="application/pdf",
                key="dl_analise_pdf",
            )


# ---------------------------------------------------------------------------
# Hub de Navegação e Main
# ---------------------------------------------------------------------------

HUB_MODULOS = [
    {
        "id": "resumo_anterior",
        "titulo": "📤 Resumo dia anterior",
        "descricao": "Resumo consolidado comparando check-in, check-out e aderência com as médias da equipe.",
    },
    {
        "id": "resumo_atual",
        "titulo": "📤 Resumo dia atual",
        "descricao": "Acompanhamento do dia em andamento com horários de corte configuráveis.",
    },
    {
        "id": "analise",
        "titulo": "🔍 Análise",
        "descricao": "Visão criteriosa com pontos positivos/negativos, gráficos, insights e exportação em PNG/PDF.",
    },
    {
        "id": "detalhe_visitas",
        "titulo": "🔬 Detalhe de Visitas",
        "descricao": "Auditoria visita a visita (permanência, intervalos, não visitados e mensagens personalizadas).",
    },
]


def _render_hub() -> None:
    st.markdown("### 🧭 Hub de Análises")
    st.caption("Selecione o módulo de análise desejado:")

    for i in range(0, len(HUB_MODULOS), 2):
        cols = st.columns(2)
        for col, mod in zip(cols, HUB_MODULOS[i:i + 2]):
            with col:
                st.markdown(
                    f"""
                    <div class="hub-card">
                        <div class="hub-card-title">{mod['titulo']}</div>
                        <div class="hub-card-desc">{mod['descricao']}</div>
                    </div>
                    """,
                    unsafe_allow_html=True,
                )
                if st.button(f"Abrir {mod['titulo']}", key=f"hub_open_{mod['id']}", use_container_width=True):
                    st.session_state["modulo_ativo"] = mod["id"]
                    st.rerun()


def main():
    if "modulo_ativo" not in st.session_state:
        st.session_state["modulo_ativo"] = None

    st.title("📊 Rote Assist")

    modulo_ativo = st.session_state["modulo_ativo"]

    if modulo_ativo is None:
        _render_hub()
        return

    # Barra superior compacta para voltar ao Hub ou alternar de módulo
    nav_cols = st.columns([0.16, 0.21, 0.21, 0.19, 0.23])
    with nav_cols[0]:
        if st.button("🏠 Hub", key="nav_hub", use_container_width=True):
            st.session_state["modulo_ativo"] = None
            st.rerun()
    for idx, mod in enumerate(HUB_MODULOS, start=1):
        with nav_cols[idx]:
            btn_type = "primary" if modulo_ativo == mod["id"] else "secondary"
            if st.button(mod["titulo"], key=f"nav_{mod['id']}", type=btn_type, use_container_width=True):
                st.session_state["modulo_ativo"] = mod["id"]
                st.rerun()

    st.markdown("---")

    if modulo_ativo == "resumo_anterior":
        _render_modulo_resumo_anterior()
    elif modulo_ativo == "resumo_atual":
        _render_modulo_resumo_atual()
    elif modulo_ativo == "analise":
        _render_modulo_analise()
    elif modulo_ativo == "detalhe_visitas":
        _render_tab_detalhe_visitas()


# ---------------------------------------------------------------------------
# Gerador de PDF da Análise Criteriosa (fpdf2)
# ---------------------------------------------------------------------------

def _gerar_pdf_analise(resultado, lista_insights: list[dict]) -> bytes:
    """
    Gera um PDF da análise criteriosa usando fpdf2.
    Retorna os bytes do PDF.
    """
    try:
        from fpdf import FPDF
    except ImportError:
        # Fallback: retorna um PDF mínimo com mensagem de erro
        return b"%PDF-1.4\n"

    from loader import minutes_to_time_str

    pdf = FPDF()
    pdf.set_auto_page_break(auto=True, margin=15)
    pdf.add_page()
    # Ao gerar PDF com as fontes internas (p.ex. Helvetica), emojis podem causar erro
    # por não serem suportados pela fonte. Para uma correção rápida, removemos
    # caracteres emoji do texto antes de escrevê-lo no PDF.
    def _strip_emoji(text: str) -> str:
        if not isinstance(text, str):
            return text
        # Remove caracteres fora do Plano Multilingue Básico (BMP), que incluem
        # a maioria dos emojis (ord > 0xFFFF).
        return "".join(ch for ch in text if ord(ch) <= 0xFFFF)

    pdf.set_font("Helvetica", "B", 18)

    nome_gestor = resultado.gestor_selecionado or "Geral"

    # Título
    pdf.set_fill_color(15, 23, 42)
    pdf.set_text_color(255, 255, 255)
    pdf.cell(0, 12, f"Analise Criteriosa - {nome_gestor}", new_x="LMARGIN", new_y="NEXT", fill=True, align="C")
    pdf.ln(2)
    pdf.set_font("Helvetica", "", 11)
    pdf.set_text_color(100, 116, 139)
    pdf.cell(0, 7, f"Periodo: {resultado.periodo}  |  {resultado.total_vendedores} vendedor(es)", new_x="LMARGIN", new_y="NEXT", align="C")
    pdf.ln(6)

    def secao(titulo: str):
        pdf.set_font("Helvetica", "B", 12)
        pdf.set_text_color(30, 41, 59)
        pdf.set_fill_color(241, 245, 249)
        pdf.cell(0, 8, titulo, new_x="LMARGIN", new_y="NEXT", fill=True)
        pdf.ln(2)

    def item(texto: str, cor=(51, 65, 85)):
        pdf.set_font("Helvetica", "", 10)
        pdf.set_text_color(*cor)
        pdf.cell(6)  # indent
        # Remove tags HTML básicas para o PDF e remove emojis
        texto_limpo = _strip_emoji(texto.replace("<b>", "").replace("</b>", ""))
        pdf.multi_cell(0, 6, f"  {texto_limpo}", new_x="LMARGIN", new_y="NEXT")

    # ---- Pontos Positivos ----
    secao("PONTOS POSITIVOS")

    if resultado.acima_aderencia:
        item(f"Aderencia acima da media ({int(resultado.media_aderencia)}%):", cor=(22, 101, 52))
        for vm in resultado.acima_aderencia:
            item(f"  - {vm.nome}: {int(vm.valor)}%", cor=(22, 101, 52))

    if resultado.abaixo_checkin:
        media_ci = minutes_to_time_str(resultado.media_checkin_min)
        item(f"Check-in pontual (antes de {media_ci}):", cor=(22, 101, 52))
        for vm in resultado.abaixo_checkin:
            item(f"  - {vm.nome}: {vm.valor}", cor=(22, 101, 52))

    if resultado.acima_tempo:
        item(f"Bom tempo no cliente (>= {int(resultado.limiar_tempo)} min):", cor=(22, 101, 52))
        for vm in resultado.acima_tempo:
            item(f"  - {vm.nome}: {int(vm.valor)} min", cor=(22, 101, 52))

    if resultado.sem_faltas:
        item("Zero visitas nao realizadas:", cor=(22, 101, 52))
        for nome in resultado.sem_faltas:
            item(f"  - {nome}", cor=(22, 101, 52))

    if not (resultado.acima_aderencia or resultado.abaixo_checkin or resultado.acima_tempo or resultado.sem_faltas):
        item("Nenhum ponto positivo identificado.")

    pdf.ln(4)

    # ---- Pontos Negativos ----
    secao("PONTOS DE ATENCAO / NEGATIVOS")

    if resultado.abaixo_aderencia:
        item(f"Aderencia abaixo da media ({int(resultado.media_aderencia)}%):", cor=(153, 27, 27))
        for vm in resultado.abaixo_aderencia:
            item(f"  - {vm.nome}: {int(vm.valor)}%", cor=(153, 27, 27))

    if resultado.acima_checkin:
        media_ci = minutes_to_time_str(resultado.media_checkin_min)
        item(f"Check-in tardio (depois de {media_ci}):", cor=(153, 27, 27))
        for vm in resultado.acima_checkin:
            item(f"  - {vm.nome}: {vm.valor}", cor=(153, 27, 27))

    if resultado.abaixo_checkout:
        media_co = minutes_to_time_str(resultado.media_checkout_min)
        item(f"Check-out antecipado (antes de {media_co}):", cor=(153, 27, 27))
        for vm in resultado.abaixo_checkout:
            item(f"  - {vm.nome}: {vm.valor}", cor=(153, 27, 27))

    if resultado.abaixo_tempo:
        item(f"Tempo insuficiente no cliente (< {int(resultado.limiar_tempo)} min):", cor=(153, 27, 27))
        for vm in resultado.abaixo_tempo:
            item(f"  - {vm.nome}: {int(vm.valor)} min", cor=(153, 27, 27))

    if resultado.nao_realizadas:
        item("Visitas nao realizadas:", cor=(153, 27, 27))
        for vm in resultado.nao_realizadas:
            item(f"  - {vm.nome}: {int(vm.valor)} visita(s)", cor=(153, 27, 27))

    if resultado.somente_remota:
        item("Apenas visitas remotas (ponto critico):", cor=(146, 64, 14))
        for nome in resultado.somente_remota:
            item(f"  - {nome}", cor=(146, 64, 14))

    if resultado.nao_realizou_visitas:
        item("Nao realizou visitas (Aderencia 0%):", cor=(153, 27, 27))
        for nome in resultado.nao_realizou_visitas:
            item(f"  - {nome}", cor=(153, 27, 27))

    if resultado.visitas_canceladas:
        item("Visitas inativadas (Aderencia ausente):", cor=(146, 64, 14))
        for nome in resultado.visitas_canceladas:
            item(f"  - {nome}", cor=(146, 64, 14))

    pdf.ln(4)

    # ---- Ranking de Aderência ----
    secao("RANKING DE ADERENCIA A ROTA")
    for i, v in enumerate(resultado.ranking_aderencia, 1):
        item(f"{i}. {v.nome}: {int(v.aderencia)}%")

    pdf.ln(4)

    # ---- Insights ----
    secao("INSIGHTS PARA TOMADA DE DECISAO")
    tipo_cor = {
        "positivo": (22, 101, 52),
        "negativo": (153, 27, 27),
        "atencao":  (120, 53, 15),
        "neutro":   (51, 65, 85),
    }
    for ins in lista_insights:
        cor = tipo_cor.get(ins["tipo"], (51, 65, 85))
        pdf.set_font("Helvetica", "B", 10)
        pdf.set_text_color(*cor)
        pdf.multi_cell(0, 6, _strip_emoji(f"{ins['icone']} {ins['titulo']}"), new_x="LMARGIN", new_y="NEXT")
        pdf.set_font("Helvetica", "", 9)
        pdf.set_text_color(100, 116, 139)
        pdf.cell(6)
        pdf.multi_cell(0, 5, _strip_emoji(f"   {ins['detalhe']}"), new_x="LMARGIN", new_y="NEXT")
        pdf.ln(2)

    # Rodapé
    pdf.ln(4)
    pdf.set_font("Helvetica", "I", 9)
    pdf.set_text_color(148, 163, 184)
    pdf.cell(0, 6, "Visitas remotas nao sao consideradas no calculo da aderencia a rota.", align="C")

    return bytes(pdf.output())


if __name__ == "__main__":
    main()
