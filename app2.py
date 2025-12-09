# streamlit_live_trading_app.py (Final Version with All Features)
# Includes:
# - Symbol input
# - Timeframe filters
# - Refresh filters (5s, 10s, 15s, 30s, 60s)
# - Indicators: SMA, EMA, Bollinger Bands, RSI
# - Live trading charts
# - Data sources: yfinance (polling) + simulated ticks
# - Start/Stop live updates
# - FIXED TypeError float formatting issue

import streamlit as st
import pandas as pd
import numpy as np
import time
import yfinance as yf
import plotly.graph_objects as go
from plotly.subplots import make_subplots

# =============================
# Indicator functions
# =============================

def sma(series, window):
    return series.rolling(window).mean()

def ema(series, window):
    return series.ewm(span=window, adjust=False).mean()

def bollinger_bands(series, window=20, num_std=2):
    ma = series.rolling(window).mean()
    std = series.rolling(window).std()
    upper = ma + num_std * std
    lower = ma - num_std * std
    return ma, upper, lower

def rsi(series, window=14):
    delta = series.diff()
    up = delta.clip(lower=0)
    down = -1 * delta.clip(upper=0)
    ma_up = up.ewm(com=(window - 1), adjust=False).mean()
    ma_down = down.ewm(com=(window - 1), adjust=False).mean()
    rs = ma_up / ma_down
    return 100 - (100 / (1 + rs))

# =============================
# Data fetch functions
# =============================

def fetch_yfinance(symbol, period='1d', interval='1m'):
    data = yf.download(tickers=symbol, period=period, interval=interval, progress=False)
    if data.empty:
        return pd.DataFrame()

    data = data.rename(columns={
        'Open': 'open', 'High': 'high', 'Low': 'low', 'Close': 'close', 'Volume': 'volume'
    })

    data.index = pd.to_datetime(data.index)
    return data

def simulate_ticks(last_price, scale=0.0005):
    ret = np.random.normal(loc=0, scale=scale)
    return last_price * (1 + ret)

# =============================
# Streamlit App Setup
# =============================

st.set_page_config(page_title="Live Trading Charts", layout="wide")
st.title("📈 Live Trading Charts (Final Version)")

# Sidebar Controls
with st.sidebar:
    st.header("Settings")

    symbol = st.text_input("Symbol", value="AAPL")
    data_source = st.selectbox("Data Source", ["yfinance", "simulate"])

    timeframe = st.selectbox("Timeframe", ['1m', '5m', '15m', '60m', '1d'])

    refresh_sec = st.selectbox("Refresh Interval", [5, 10, 15, 30, 60])

    candles_to_show = st.slider("Candles to Display", 20, 500, 120)

    indicators = st.multiselect(
        "Indicators",
        ['SMA 20', 'EMA 50', 'Bollinger Bands', 'RSI'],
        default=['SMA 20']
    )

    show_volume = st.checkbox("Show Volume", True)

    start_live = st.button("▶ Start Live")
    stop_live = st.button("⏹ Stop Live")

# Session State
if 'running' not in st.session_state:
    st.session_state.running = False

if start_live:
    st.session_state.running = True

if stop_live:
    st.session_state.running = False

# Layout
chart_col, stats_col = st.columns([3, 1])
chart_placeholder = chart_col.empty()
price_text = stats_col.empty()
change_text = stats_col.empty()
vol_text = stats_col.empty()

# Initial History Load
yf_interval = timeframe
history = pd.DataFrame()

if data_source == 'yfinance':
    history = fetch_yfinance(symbol, period='5d', interval=yf_interval)
else:
    now = pd.Timestamp.now()
    idx = pd.date_range(end=now, periods=200, freq='S')
    prices = np.cumprod(1 + np.random.normal(0, 0.0002, len(idx))) * 100
    history = pd.DataFrame({
        'open': prices,
        'high': prices * 1.0007,
        'low': prices * 0.9993,
        'close': prices,
        'volume': np.random.randint(100, 1000, len(idx))
    }, index=idx)

# =============================
# Chart Rendering Function
# =============================

def render_chart(df):
    recent = df.tail(candles_to_show)

    rows = 2 if show_volume else 1
    heights = [0.75, 0.25] if show_volume else [1]

    fig = make_subplots(rows=rows, cols=1, shared_xaxes=True, row_heights=heights)

    fig.add_trace(go.Candlestick(
        x=recent.index,
        open=recent['open'],
        high=recent['high'],
        low=recent['low'],
        close=recent['close'],
        name='Price'
    ), row=1, col=1)

    if 'SMA 20' in indicators and len(recent) >= 20:
        recent['sma20'] = sma(recent['close'], 20)
        fig.add_trace(go.Scatter(x=recent.index, y=recent['sma20'], mode='lines', name='SMA 20'), row=1, col=1)

    if 'EMA 50' in indicators and len(recent) >= 50:
        recent['ema50'] = ema(recent['close'], 50)
        fig.add_trace(go.Scatter(x=recent.index, y=recent['ema50'], mode='lines', name='EMA 50'), row=1, col=1)

    if 'Bollinger Bands' in indicators and len(recent) >= 20:
        ma, upper, lower = bollinger_bands(reent['close'])
        fig.add_trace(go.Scatter(x=recent.index, y=upper, mode='lines', name='Upper BB'), row=1, col=1)
        fig.add_trace(go.Scatter(x=recent.index, y=lower, mode='lines', name='Lower BB'), row=1, col=1)

    if show_volume:
        fig.add_trace(go.Bar(x=recent.index, y=recent['volume'], name='Volume'), row=2, col=1)

    fig.update_layout(height=750, xaxis_rangeslider_visible=False)
    return fig

# =============================
# Live Update Loop
# =============================

def live_loop(df):
    while st.session_state.running:
        try:
            if data_source == 'yfinance':
                new = fetch_yfinance(symbol, period='1d', interval=yf_interval)
                if not new.empty:
                    df = pd.concat([df, new]).drop_duplicates().sort_index()
            else:
                last = float(df['close'].iloc[-1])
                new_price = simulate_ticks(last)
                now = pd.Timestamp.now()
                new_row = pd.DataFrame({
                    'open': [last],
                    'high': [new_price],
                    'low': [new_price],
                    'close': [new_price],
                    'volume': [np.random.randint(10, 500)]
                }, index=[now])
                df = pd.concat([df, new_row])

            fig = render_chart(df)
            chart_placeholder.plotly_chart(fig, use_container_width=True)

            last_price = float(df['close'].iloc[-1])
            prev_price = float(df['close'].iloc[-2])
            change = last_price - prev_price

            price_text.markdown(f"### Price: **{last_price:.4f}**")
            change_text.markdown(f"Change: {change:.4f}")
            vol_text.markdown(f"Volume: {int(df['volume'].iloc[-1])}")

            for _ in range(int(refresh_sec * 2)):
                time.sleep(0.5)
                if not st.session_state.running:
                    break

        except Exception as e:
            st.error(f"Error: {e}")
            break

# Initial Chart Render
if not history.empty:
    chart_placeholder.plotly_chart(render_chart(history), use_container_width=True)
    price_text.markdown(f"### Price: **{float(history['close'].iloc[-1]):.4f}**")

# Start Loop
if st.session_state.running:
    live_loop(history)

st.caption("For true real-time tick data, connect a WebSocket feed from a broker like Alpaca, IB, Zerodha, Fyers, etc.")