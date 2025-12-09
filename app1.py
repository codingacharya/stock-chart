# streamlit_live_trading_app.py
# Live trading charts with filters and refresh intervals (5s, 10s, 30s, ...)
# Features:
# - Symbol input
# - Data source: yfinance (historical polling) or simulated 'tick' stream for high-frequency demo
# - Timeframe selection (1m,5m,15m,1h,1d)
# - Refresh interval selection (5s,10s,30s,60s)
# - Indicators: SMA, EMA, Bollinger Bands, RSI
# - Volume chart
# - Start / Stop live updates

import streamlit as st
import pandas as pd
import numpy as np
import time
import yfinance as yf
import plotly.graph_objects as go
from plotly.subplots import make_subplots

# --- Helper indicator functions ---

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

# --- Data fetch / simulate ---

def fetch_yfinance(symbol, period='1d', interval='1m'):
    # yfinance returns timezone-aware index; convert to local time if needed
    data = yf.download(tickers=symbol, period=period, interval=interval, progress=False)
    if data.empty:
        return pd.DataFrame()
    data = data.rename(columns={
        'Open': 'open', 'High': 'high', 'Low': 'low', 'Close': 'close', 'Volume': 'volume'
    })
    data.index = pd.to_datetime(data.index)
    return data


def simulate_ticks(last_price, n=1, scale=0.0005):
    # create n synthetic ticks around last_price
    prices = [last_price]
    for _ in range(n):
        ret = np.random.normal(loc=0, scale=scale)
        prices.append(prices[-1] * (1 + ret))
    return prices[1:]

# --- Streamlit app ---

st.set_page_config(page_title="Live Trading Charts", layout="wide")
st.title("Live Trading Charts — Streamlit")

# Sidebar controls
with st.sidebar:
    st.header("Controls")
    symbol = st.text_input("Symbol (Yahoo Finance)", value="AAPL")
    data_source = st.selectbox("Data source", options=["yfinance", "simulate"], index=0)
    timeframe = st.selectbox("Chart timeframe (for history)", options=['1m','5m','15m','60m','1d'], index=0)
    refresh_sec = st.selectbox("Refresh interval (seconds)", options=[5,10,15,30,60], index=0)
    candles_to_show = st.slider("Candles to show", min_value=20, max_value=500, value=100, step=10)
    indicators = st.multiselect("Indicators", options=['SMA 20','EMA 50','Bollinger Bands','RSI'], default=['SMA 20'])
    show_volume = st.checkbox("Show Volume", value=True)
    start_live = st.button("Start Live")
    stop_live = st.button("Stop Live")

# Session state for running control
if 'running' not in st.session_state:
    st.session_state.running = False

if start_live:
    st.session_state.running = True

if stop_live:
    st.session_state.running = False

# Layout: chart + stats
chart_col, stats_col = st.columns([3,1])

with chart_col:
    chart_placeholder = st.empty()
with stats_col:
    st.subheader("Stats")
    price_text = st.empty()
    change_text = st.empty()
    vol_text = st.empty()

# Initial historical load
# yfinance interval mapping: if timeframe='1m' or '5m' etc - we fetch last 1d with specified interval
yf_interval = timeframe
if timeframe == '1d':
    yf_interval = '1d'

history = fetch_yfinance(symbol, period='5d', interval=yf_interval) if data_source == 'yfinance' else pd.DataFrame()

# If using simulate and no history, create a small dataframe
if data_source == 'simulate' and history.empty:
    now = pd.Timestamp.now()
    idx = pd.date_range(end=now, periods=120, freq='S')  # second frequency base
    prices = np.cumprod(1 + np.random.normal(0, 0.0002, size=len(idx))) * 100
    history = pd.DataFrame({'open':prices, 'high':prices*1.0005, 'low':prices*0.9995, 'close':prices, 'volume': np.random.randint(100,1000,size=len(idx))}, index=idx)

# Main live loop (non-blocking style using reruns)

# We'll implement a loop that updates until stopped. The loop is careful to give Streamlit chances to process stop button clicks.

def render_chart(df):
    # df must have columns open, high, low, close, volume
    recent = df.tail(candles_to_show)
    fig = make_subplots(rows=2 if show_volume else 1, cols=1, shared_xaxes=True, vertical_spacing=0.03, row_heights=[0.75,0.25] if show_volume else [1])

    # Candlestick
    fig.add_trace(go.Candlestick(x=recent.index, open=recent['open'], high=recent['high'], low=recent['low'], close=recent['close'], name='Price'), row=1, col=1)

    # Indicators
    if 'SMA 20' in indicators and len(recent) >= 20:
        recent['sma20'] = sma(recent['close'], 20)
        fig.add_trace(go.Scatter(x=recent.index, y=recent['sma20'], mode='lines', name='SMA 20'), row=1, col=1)
    if 'EMA 50' in indicators and len(recent) >= 50:
        recent['ema50'] = ema(recent['close'], 50)
        fig.add_trace(go.Scatter(x=recent.index, y=recent['ema50'], mode='lines', name='EMA 50'), row=1, col=1)
    if 'Bollinger Bands' in indicators and len(recent) >= 20:
        ma, upper, lower = bollinger_bands(recent['close'], window=20, num_std=2)
        fig.add_trace(go.Scatter(x=recent.index, y=upper, mode='lines', name='BB Upper', line={'dash':'dot'}), row=1, col=1)
        fig.add_trace(go.Scatter(x=recent.index, y=lower, mode='lines', name='BB Lower', line={'dash':'dot'}), row=1, col=1)
    if show_volume:
        fig.add_trace(go.Bar(x=recent.index, y=recent['volume'], name='Volume'), row=2, col=1)

    # Layout
    fig.update_layout(xaxis_rangeslider_visible=False, height=700, margin=dict(t=25))
    return fig

# Live updating function

def live_loop(df):
    last_price = df['close'].iloc[-1]
    while st.session_state.running:
        try:
            if data_source == 'yfinance':
                # fetch last chunk
                new = fetch_yfinance(symbol, period='1d', interval=yf_interval)
                if not new.empty:
                    df = pd.concat([df, new]).drop_duplicates().sort_index()
            else:
                # simulate a new tick every refresh interval
                ticks = simulate_ticks(df['close'].iloc[-1], n=1)
                now = pd.Timestamp.now()
                new_row = pd.DataFrame({'open':[df['close'].iloc[-1]], 'high':[ticks[0]], 'low':[ticks[0]], 'close':[ticks[0]], 'volume':[np.random.randint(1,500)]}, index=[now])
                df = pd.concat([df, new_row])

            # compute indicators before rendering
            fig = render_chart(df.copy())

            # update stats
            last = df['close'].iloc[-1]
            ch = (last - df['close'].iloc[-2]) if len(df) > 1 else 0
            price_text.markdown(f"**{symbol}**: {last:.4f}")
            change_text.markdown(f"Change: {ch:.4f}")
            vol_text.markdown(f"Volume: {int(df['volume'].iloc[-1])}")

            chart_placeholder.plotly_chart(fig, use_container_width=True)

            # sleep for refresh interval but check stop in small increments
            slept = 0
            while slept < refresh_sec:
                time.sleep(0.5)
                slept += 0.5
                if not st.session_state.running:
                    break
        except Exception as e:
            st.error(f"Error during live update: {e}")
            st.session_state.running = False
            break

# Render initial snapshot
if not history.empty:
    fig0 = render_chart(history)
    chart_placeholder.plotly_chart(fig0, use_container_width=True)
    last = history['close'].iloc[-1]
    price_text.markdown(f"**{symbol}**: {last:.4f}")
    vol_text.markdown(f"Volume: {int(history['volume'].iloc[-1])}")
else:
    chart_placeholder.info("No historical data available for this symbol/data source.")

# If running, start the live loop
if st.session_state.running:
    live_loop(history)

# Final notes
st.caption("Note: 'yfinance' polling has limits and may not provide per-second ticks. Use 'simulate' for high-frequency demo. For real-time exchange feeds, integrate a websocket/market-data API (Alpaca/Polygon/IB) and replace the fetch code accordingly.")
