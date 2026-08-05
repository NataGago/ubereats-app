import os
from databricks import sql
from databricks.sdk.core import Config
import streamlit as st
import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
from datetime import datetime

# Ensure environment variable is set correctly
assert os.getenv('DATABRICKS_WAREHOUSE_ID'), "DATABRICKS_WAREHOUSE_ID must be set in app.yaml."

# Databricks config
cfg = Config()

# Query the SQL warehouse with the user credentials
def sql_query_with_user_token(query: str, user_token: str) -> pd.DataFrame:
    """Execute a SQL query and return the result as a pandas DataFrame."""
    with sql.connect(
        server_hostname=cfg.host,
        http_path=f"/sql/1.0/warehouses/{cfg.warehouse_id}",
        access_token=user_token
    ) as connection:
        with connection.cursor() as cursor:
            cursor.execute(query)
            return cursor.fetchall_arrow().to_pandas()

# Page config
st.set_page_config(layout="wide", page_title="UberEats Analytics Dashboard", page_icon="🍔")

# Extract user access token
user_token = st.context.headers.get('X-Forwarded-Access-Token')

# Header
st.title("🍔 UberEats Analytics Dashboard")
st.markdown("Análise completa de pedidos, receitas e tendências")

# Load data with caching
@st.cache_data(ttl=300)
def load_daily_summary():
    query = """
    SELECT 
        order_date,
        total_orders,
        total_revenue,
        avg_order_value,
        orders_morning,
        orders_afternoon,
        orders_evening,
        orders_night,
        orders_peak_hours,
        revenue_peak_hours,
        is_weekend,
        day_name,
        high_value_order_pct,
        orders_per_customer,
        year,
        month,
        month_name
    FROM ubereats.default.gold_daily_order_summary
    WHERE order_date >= '2024-01-01'
    ORDER BY order_date DESC
    LIMIT 1000
    """
    return sql_query_with_user_token(query, user_token)

@st.cache_data(ttl=300)
def load_orders_detail():
    query = """
    SELECT 
        order_id,
        order_date,
        payment.method as payment_method,
        payment.provider as payment_provider,
        payment.platform_fee as platform_fee,
        payment.provider_fee as provider_fee,
        size(items) as num_items,
        status_json
    FROM ubereats.default.gold_orders_normalized
    LIMIT 5000
    """
    return sql_query_with_user_token(query, user_token)

@st.cache_data(ttl=300)
def load_items():
    query = """
    SELECT 
        product_id,
        product_name,
        cuisine_type,
        unit_price
    FROM ubereats.default.gold_items_enriched
    LIMIT 5000
    """
    return sql_query_with_user_token(query, user_token)

# Load all data
try:
    daily_summary = load_daily_summary()
    orders_detail = load_orders_detail()
    items = load_items()
    
    # Convert date columns
    daily_summary['order_date'] = pd.to_datetime(daily_summary['order_date'])
    orders_detail['order_date'] = pd.to_datetime(orders_detail['order_date'])
    
    # === KPIs Section ===
    st.markdown("---")
    st.subheader("📊 Métricas Principais")
    
    col1, col2, col3, col4, col5 = st.columns(5)
    
    with col1:
        total_orders = daily_summary['total_orders'].sum()
        st.metric("Total de Pedidos", f"{total_orders:,.0f}")
    
    with col2:
        total_revenue = daily_summary['total_revenue'].sum()
        st.metric("Receita Total", f"R$ {total_revenue:,.2f}")
    
    with col3:
        avg_order_value = daily_summary['avg_order_value'].mean()
        st.metric("Valor Médio do Pedido", f"R$ {avg_order_value:.2f}")
    
    with col4:
        avg_orders_per_customer = daily_summary['orders_per_customer'].mean()
        st.metric("Pedidos por Cliente", f"{avg_orders_per_customer:.2f}")
    
    with col5:
        high_value_pct = daily_summary['high_value_order_pct'].mean()
        st.metric("% Pedidos Alto Valor", f"{high_value_pct:.1f}%")
    
    # === Revenue Trend ===
    st.markdown("---")
    st.subheader("📈 Tendência de Receita ao Longo do Tempo")
    
    revenue_by_date = daily_summary.groupby('order_date')['total_revenue'].sum().reset_index()
    fig_revenue = px.line(revenue_by_date, x='order_date', y='total_revenue',
                         labels={'order_date': 'Data', 'total_revenue': 'Receita (R$)'},
                         title='Receita Diária')
    fig_revenue.update_traces(line_color='#00C853', line_width=3)
    fig_revenue.update_layout(height=400)
    st.plotly_chart(fig_revenue, use_container_width=True)
    
    # === Two columns for charts ===
    col1, col2 = st.columns(2)
    
    with col1:
        st.subheader("🕐 Pedidos por Período do Dia")
        
        # Aggregate time periods
        time_periods = pd.DataFrame({
            'Período': ['Manhã', 'Tarde', 'Noite', 'Madrugada'],
            'Pedidos': [
                daily_summary['orders_morning'].sum(),
                daily_summary['orders_afternoon'].sum(),
                daily_summary['orders_evening'].sum(),
                daily_summary['orders_night'].sum()
            ]
        })
        
        fig_time = px.bar(time_periods, x='Período', y='Pedidos',
                         color='Pedidos', color_continuous_scale='Viridis',
                         title='Distribuição de Pedidos por Período')
        fig_time.update_layout(height=350)
        st.plotly_chart(fig_time, use_container_width=True)
    
    with col2:
        st.subheader("📅 Pedidos por Dia da Semana")
        
        orders_by_day = daily_summary.groupby('day_name')['total_orders'].sum().reset_index()
        # Order days of week
        day_order = ['Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday', 'Sunday']
        orders_by_day['day_name'] = pd.Categorical(orders_by_day['day_name'], categories=day_order, ordered=True)
        orders_by_day = orders_by_day.sort_values('day_name')
        
        fig_day = px.bar(orders_by_day, x='day_name', y='total_orders',
                        labels={'day_name': 'Dia da Semana', 'total_orders': 'Total de Pedidos'},
                        color='total_orders', color_continuous_scale='Blues')
        fig_day.update_layout(height=350)
        st.plotly_chart(fig_day, use_container_width=True)
    
    # === Payment Methods ===
    col1, col2 = st.columns(2)
    
    with col1:
        st.subheader("💳 Métodos de Pagamento")
        
        payment_methods = orders_detail['payment_method'].value_counts().reset_index()
        payment_methods.columns = ['Método', 'Quantidade']
        
        fig_payment = px.pie(payment_methods, values='Quantidade', names='Método',
                            title='Distribuição dos Métodos de Pagamento',
                            color_discrete_sequence=px.colors.qualitative.Set3)
        fig_payment.update_layout(height=350)
        st.plotly_chart(fig_payment, use_container_width=True)
    
    with col2:
        st.subheader("🏦 Provedores de Pagamento")
        
        payment_providers = orders_detail['payment_provider'].value_counts().reset_index()
        payment_providers.columns = ['Provedor', 'Quantidade']
        
        fig_provider = px.pie(payment_providers, values='Quantidade', names='Provedor',
                             title='Distribuição dos Provedores',
                             color_discrete_sequence=px.colors.qualitative.Pastel)
        fig_provider.update_layout(height=350)
        st.plotly_chart(fig_provider, use_container_width=True)
    
    # === Cuisine Types ===
    st.markdown("---")
    st.subheader("🍽️ Tipos de Culinária Mais Populares")
    
    cuisine_counts = items['cuisine_type'].value_counts().head(10).reset_index()
    cuisine_counts.columns = ['Culinária', 'Quantidade']
    
    fig_cuisine = px.bar(cuisine_counts, x='Quantidade', y='Culinária',
                        orientation='h',
                        title='Top 10 Tipos de Culinária',
                        color='Quantidade', color_continuous_scale='Reds')
    fig_cuisine.update_layout(height=400)
    st.plotly_chart(fig_cuisine, use_container_width=True)
    
    # === Top Products ===
    st.markdown("---")
    st.subheader("⭐ Produtos Mais Caros")
    
    top_products = items.nlargest(15, 'unit_price')[['product_name', 'cuisine_type', 'unit_price']]
    top_products = top_products.sort_values('unit_price', ascending=True)
    
    fig_products = px.bar(top_products, x='unit_price', y='product_name',
                         orientation='h',
                         title='Top 15 Produtos por Preço',
                         color='cuisine_type',
                         labels={'unit_price': 'Preço (R$)', 'product_name': 'Produto'},
                         color_discrete_sequence=px.colors.qualitative.Bold)
    fig_products.update_layout(height=500)
    st.plotly_chart(fig_products, use_container_width=True)
    
    # === Weekend vs Weekday ===
    st.markdown("---")
    st.subheader("🗓️ Comparação: Fim de Semana vs Dias de Semana")
    
    col1, col2 = st.columns(2)
    
    with col1:
        weekend_comparison = daily_summary.groupby('is_weekend').agg({
            'total_orders': 'sum',
            'total_revenue': 'sum',
            'avg_order_value': 'mean'
        }).reset_index()
        weekend_comparison['is_weekend'] = weekend_comparison['is_weekend'].map({True: 'Fim de Semana', False: 'Dias de Semana'})
        
        fig_weekend_orders = px.bar(weekend_comparison, x='is_weekend', y='total_orders',
                                   labels={'is_weekend': '', 'total_orders': 'Total de Pedidos'},
                                   title='Pedidos: Fim de Semana vs Dias de Semana',
                                   color='is_weekend',
                                   color_discrete_map={'Fim de Semana': '#FF6B6B', 'Dias de Semana': '#4ECDC4'})
        fig_weekend_orders.update_layout(showlegend=False, height=350)
        st.plotly_chart(fig_weekend_orders, use_container_width=True)
    
    with col2:
        fig_weekend_revenue = px.bar(weekend_comparison, x='is_weekend', y='total_revenue',
                                    labels={'is_weekend': '', 'total_revenue': 'Receita Total (R$)'},
                                    title='Receita: Fim de Semana vs Dias de Semana',
                                    color='is_weekend',
                                    color_discrete_map={'Fim de Semana': '#FF6B6B', 'Dias de Semana': '#4ECDC4'})
        fig_weekend_revenue.update_layout(showlegend=False, height=350)
        st.plotly_chart(fig_weekend_revenue, use_container_width=True)
    
    # === Peak Hours Analysis ===
    st.markdown("---")
    st.subheader("⏰ Análise de Horários de Pico")
    
    col1, col2, col3 = st.columns(3)
    
    with col1:
        peak_orders = daily_summary['orders_peak_hours'].sum()
        total_orders_all = daily_summary['total_orders'].sum()
        peak_pct = (peak_orders / total_orders_all) * 100
        st.metric("Pedidos em Horário de Pico", f"{peak_orders:,.0f}", f"{peak_pct:.1f}% do total")
    
    with col2:
        peak_revenue = daily_summary['revenue_peak_hours'].sum()
        total_rev = daily_summary['total_revenue'].sum()
        peak_rev_pct = (peak_revenue / total_rev) * 100
        st.metric("Receita em Horário de Pico", f"R$ {peak_revenue:,.2f}", f"{peak_rev_pct:.1f}% do total")
    
    with col3:
        avg_peak_order_value = peak_revenue / peak_orders if peak_orders > 0 else 0
        st.metric("Valor Médio (Pico)", f"R$ {avg_peak_order_value:.2f}")
    
    # === Monthly Revenue ===
    st.markdown("---")
    st.subheader("📆 Receita Mensal")
    
    monthly_revenue = daily_summary.groupby(['year', 'month', 'month_name'])['total_revenue'].sum().reset_index()
    monthly_revenue = monthly_revenue.sort_values(['year', 'month'])
    monthly_revenue['period'] = monthly_revenue['month_name'] + ' ' + monthly_revenue['year'].astype(str)
    
    fig_monthly = px.bar(monthly_revenue, x='period', y='total_revenue',
                        labels={'period': 'Mês', 'total_revenue': 'Receita (R$)'},
                        title='Receita por Mês',
                        color='total_revenue',
                        color_continuous_scale='Greens')
    fig_monthly.update_layout(height=400, xaxis_tickangle=-45)
    st.plotly_chart(fig_monthly, use_container_width=True)
    
    # === Raw Data Tables ===
    st.markdown("---")
    st.subheader("📋 Dados Detalhados")
    
    tab1, tab2, tab3 = st.tabs(["Resumo Diário", "Detalhes de Pedidos", "Produtos"])
    
    with tab1:
        st.dataframe(daily_summary.head(100), use_container_width=True, height=400)
    
    with tab2:
        st.dataframe(orders_detail.head(100), use_container_width=True, height=400)
    
    with tab3:
        st.dataframe(items.head(100), use_container_width=True, height=400)

except Exception as e:
    st.error(f"Erro ao carregar dados: {str(e)}")
    st.info("Verifique se as tabelas ubereats.default.* estão acessíveis e contêm dados.")
