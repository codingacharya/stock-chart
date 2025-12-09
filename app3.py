# streamlit_live_trading_app.py — Ultimate Feature Set
# Features included:
# - Symbol input, timeframe filters, refresh intervals (5s,10s,15s,30s,60s)
# - Data sources: yfinance (polling), simulated ticks, and WebSocket template for Alpaca/Polygon (placeholders)
# - Indicators: SMA, EMA, Bollinger Bands, RSI, MACD, Supertrend
# - Trade signals: SMA crossover, RSI overbought/oversold, MACD cross, Supertrend signals
# - Alerts: visual toast alerts + audible beep (generated) when signals fire
# - CSV export / download of streamed OHLCV
# - Buy / Sell mock execution buttons + order log (with optional Alpaca execution placeholders)
# - Start / Stop live updates, configurable candle window, volume pane, indicator toggles
# - Robust handling of Pandas scalars vs Series to avoid formatting errors

import streamlit as st
import pandas as pd
import numpy as np
import time
import io
import os
import base64
import math
import yfinance as yf
import plotly.graph_objects as go
from plotly.subplots import make_subplots

# ---------------------------
# Indicator implementations
# ---------------------------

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

def macd(series, fast=12, slow=26, signal=9):
    fast_ema = ema(series, fast)
    slow_ema = ema(series, slow)
    macd_line = fast_ema - slow_ema
    signal_line = ema(macd_line, signal)
    hist = macd_line - signal_line
    return macd_line, signal_line, hist

# Supertrend implementation
def atr(df, n=14):
    high = df['high']
    low = df['low']
    close = df['close']
    tr1 = high - low
    tr2 = (high - close.shift()).abs()
    tr3 = (low - close.shift()).abs()
    tr = pd.concat([tr1, tr2, tr3], axis=1).max(axis=1)
    return tr.rolling(n).mean()

def supertrend(df, period=10, multiplier=3):
    hl2 = (df['high'] + df['low']) / 2
    atr_val = atr(df, period)
    upperband = hl2 + (multiplier * atr_val)
    lowerband = hl2 - (multiplier * atr_val)
    final_upper = upperband.copy()
    final_lower = lowerband.copy()
    trend = [True] * len(df)

    for i in range(1, len(df)):
        if df['close'].iloc[i] > final_upper.iloc[i-1]:
            trend[i] = True
        elif df['close'].iloc[i] < final_lower.iloc[i-1]:
            trend[i] = False
        else:
            trend[i] = trend[i-1]
            if trend[i] and final_lower.iloc[i] < final_lower.iloc[i-1]:
                final_lower.iloc[i] = final_lower.iloc[i-1]
            if not trend[i] and final_upper.iloc[i] > final_upper.iloc[i-1]:
                final_upper.iloc[i] = final_upper.iloc[i-1]

    st_trend = pd.Series(trend, index=df.index)
    return final_upper, final_lower, st_trend

# ---------------------------
# Utilities
# ---------------------------

def safe_float(x):
    # Converts pandas scalar/Series/ndarray to Python float safely
    try:
        return float(np.array(x).flatten()[0])
    except Exception:
        return float(x)

# small beep generator for alerts (sinewave) -> returns audio bytes
def generate_beep(duration_s=0.2, freq=880, sr=22050):
    t = np.linspace(0, duration_s, int(sr*duration_s), False)
    tone = 0.5 * np.sin(2 * np.pi * freq * t)
    audio = np.int16(tone * 32767)
    wav_io = io.BytesIO()
    # write WAV header manually
    import wave
    with wave.open(wav_io, 'wb') as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes(audio.tobytes())
    wav_io.seek(0)
    return wav_io.read()

# ---------------------------
# Data fetch / simulate
# ---------------------------

def fetch_yfinance(symbol, period='1d', interval='1m'):
    data = yf.download(tickers=symbol, period=period, interval=interval, progress=False)
    if data.empty:
        return pd.DataFrame()
    data = data.rename(columns={'Open':'open','High':'high','Low':'low','Close':'close','Volume':'volume'})
    data.index = pd.to_datetime(data.index)
    return data

def simulate_tick(last_price, scale=0.0005):
    return last_price * (1 + np.random.normal(0, scale))

# ---------------------------
# Streamlit UI
# ---------------------------

st.set_page_config(page_title="Ultimate Live Trading App", layout="wide")
st.title("⚡ Ultimate Live Trading Charts & Signals")

# Sidebar controls
with st.sidebar:
    st.header("Controls")
    symbol = st.text_input("Symbol (Yahoo)", value="AAPL")
    data_source = st.selectbox("Data Source", ["yfinance", "simulate", "websocket (placeholder)"])
    timeframe = st.selectbox("Timeframe", ['1m','5m','15m','60m','1d'])
    refresh_sec = st.selectbox("Refresh Interval (s)", [5,10,15,30,60], index=0)
    candles_to_show = st.slider("Candles to show", 20, 800, 200)
    indicators = st.multiselect("Indicators", ['SMA 20','EMA 50','Bollinger Bands','RSI','MACD','Supertrend'], default=['SMA 20','RSI'])
    show_volume = st.checkbox("Show Volume", value=True)
    enable_signals = st.checkbox("Enable Automated Signals", value=True)
    start_live = st.button("Start Live")
    stop_live = st.button("Stop Live")

# order execution / logging
if 'orders' not in st.session_state:
    st.session_state.orders = []

if 'running' not in st.session_state:
    st.session_state.running = False

if start_live:
    st.session_state.running = True
if stop_live:
    st.session_state.running = False

# layout
chart_col, control_col = st.columns([3,1])
chart_area = chart_col.empty()
stats_area = control_col.empty()

# Load initial history
yf_interval = timeframe
history = pd.DataFrame()
if data_source == 'yfinance':
    history = fetch_yfinance(symbol, period='5d', interval=yf_interval)
elif data_source == 'simulate':
    now = pd.Timestamp.now()
    idx = pd.date_range(end=now, periods=500, freq='S')
    prices = np.cumprod(1 + np.random.normal(0, 0.0002, len(idx))) * 100
    history = pd.DataFrame({'open':prices,'high':prices*1.0007,'low':prices*0.9993,'close':prices,'volume':np.random.randint(50,500,len(idx))}, index=idx)
else:
    history = pd.DataFrame()

# ---------------------------
# Chart render function
# ---------------------------

def render_chart(df):
    df = df.copy()
    recent = df.tail(candles_to_show)

    rows = 2 if show_volume else 1
    heights = [0.72, 0.28] if show_volume else [1]
    fig = make_subplots(rows=rows, cols=1, shared_xaxes=True, row_heights=heights)

    fig.add_trace(go.Candlestick(x=recent.index, open=recent['open'], high=recent['high'], low=recent['low'], close=recent['close'], name='Price'), row=1, col=1)

    # Indicators
    if 'SMA 20' in indicators and len(recent) >= 20:
        recent['sma20'] = sma(recent['close'], 20)
        fig.add_trace(go.Scatter(x=recent.index, y=recent['sma20'], mode='lines', name='SMA 20'), row=1, col=1)
    if 'EMA 50' in indicators and len(recent) >= 50:
        recent['ema50'] = ema(recent['close'], 50)
        fig.add_trace(go.Scatter(x=recent.index, y=recent['ema50'], mode='lines', name='EMA 50'), row=1, col=1)
    if 'Bollinger Bands' in indicators and len(recent) >= 20:
        ma, upper, lower = bollinger_bands(recent['close'], 20, 2)
        fig.add_trace(go.Scatter(x=recent.index, y=upper, mode='lines', name='BB Upper', line={'dash':'dot'}), row=1, col=1)
        fig.add_trace(go.Scatter(x=recent.index, y=lower, mode='lines', name='BB Lower', line={'dash':'dot'}), row=1, col=1)
    if 'RSI' in indicators and len(recent) >= 15:
        recent['rsi'] = rsi(recent['close'], 14)
        # place separate small RSI subplot below price if you like — kept simple for now
    if 'MACD' in indicators and len(recent) >= 26:
        recent['macd'], recent['macd_sig'], recent['macd_hist'] = macd(recent['close'])
    if 'Supertrend' in indicators and len(recent) >= 20:
        upper, lower, st_trend = supertrend(recent, period=10, multiplier=3)
        recent['st_trend'] = st_trend
        # draw Supertrend as colored background via shapes or lines
        fig.add_trace(go.Scatter(x=recent.index, y=upper, mode='lines', name='ST Upper', line={'width':1,'dash':'dot'}), row=1, col=1)
        fig.add_trace(go.Scatter(x=recent.index, y=lower, mode='lines', name='ST Lower', line={'width':1,'dash':'dot'}), row=1, col=1)

    if show_volume:
        fig.add_trace(go.Bar(x=recent.index, y=recent['volume'], name='Volume'), row=2, col=1)

    fig.update_layout(height=720, xaxis_rangeslider_visible=False, margin=dict(t=25))
    return fig

# ---------------------------
# Signals generation
# ---------------------------

def compute_signals(df):
    s = {}
    close = df['close']
    if len(df) < 2:
        return s

    # SMA crossover (20/50)
    if len(df) >= 50:
        sma_short = sma(close, 20)
        sma_long = sma(close, 50)
        if sma_short.iloc[-2] < sma_long.iloc[-2] and sma_short.iloc[-1] > sma_long.iloc[-1]:
            s['sma_cross'] = 'bullish'
        elif sma_short.iloc[-2] > sma_long.iloc[-2] and sma_short.iloc[-1] < sma_long.iloc[-1]:
            s['sma_cross'] = 'bearish'

    # RSI
    if 'RSI' in indicators and len(df) >= 15:
        r = rsi(close, 14)
        if r.iloc[-1] > 70:
            s['rsi'] = 'overbought'
        elif r.iloc[-1] < 30:
            s['rsi'] = 'oversold'

    # MACD cross
    if 'MACD' in indicators and len(df) >= 26:
        m, sig, hist = macd(close)
        if m.iloc[-2] < sig.iloc[-2] and m.iloc[-1] > sig.iloc[-1]:
            s['macd'] = 'bullish'
        elif m.iloc[-2] > sig.iloc[-2] and m.iloc[-1] < sig.iloc[-1]:
            s['macd'] = 'bearish'

    # Supertrend
    if 'Supertrend' in indicators and len(df) >= 20:
        _, _, st_trend = supertrend(df.tail(100), period=10, multiplier=3)
        if st_trend.iloc[-1] and not st_trend.iloc[-2]:
            s['supertrend'] = 'bullish'
        elif not st_trend.iloc[-1] and st_trend.iloc[-2]:
            s['supertrend'] = 'bearish'

    return s

# ---------------------------
# Order execution (mock + Alpaca placeholder)
# ---------------------------

def place_order_mock(side, qty, price):
    order = {'time': pd.Timestamp.now(), 'symbol': symbol, 'side': side, 'qty': qty, 'price': price}
    st.session_state.orders.append(order)
    return order

# Placeholder for Alpaca order (user must set env variables ALPACA_KEY, ALPACA_SECRET, ALPACA_BASE_URL)
def place_order_alpaca(side, qty, price):
    try:
        from alpaca_trade_api.rest import REST
        key = os.environ.get('ALPACA_KEY')
        secret = os.environ.get('ALPACA_SECRET')
        base = os.environ.get('ALPACA_BASE_URL', 'https://paper-api.alpaca.markets')
        api = REST(key, secret, base)
        order = api.submit_order(symbol=symbol, qty=qty, side=side, type='market', time_in_force='gtc')
        return {'alpaca_order': str(order)}
    except Exception as e:
        return {'error': str(e)}

# ---------------------------
# CSV export helper
# ---------------------------

def df_to_csv_bytes(df):
    csv = df.to_csv().encode('utf-8')
    return csv

# ---------------------------
# Live loop
# ---------------------------

def live_loop(df):
    beep = generate_beep()
    last_signal_time = None

    while st.session_state.running:
        try:
            if data_source == 'yfinance':
                new = fetch_yfinance(symbol, period='1d', interval=yf_interval)
                if not new.empty:
                    df = pd.concat([df, new]).drop_duplicates().sort_index()
            elif data_source == 'simulate':
                last_p = safe_float(df['close'].iloc[-1])
                new_p = simulate_tick(last_p)
                now = pd.Timestamp.now()
                new_row = pd.DataFrame({'open':[last_p], 'high':[new_p], 'low':[new_p], 'close':[new_p], 'volume':[np.random.randint(1,500)]}, index=[now])
                df = pd.concat([df, new_row])
            else:
                # websocket placeholder -- in production you'd push websocket ticks into df
                time.sleep(1)

            # render chart
            chart_area.plotly_chart(render_chart(df), use_container_width=True)

            # compute signals
            signals = compute_signals(df.tail(500)) if enable_signals else {}

            # show stats & signals
            last_price = safe_float(df['close'].iloc[-1])
            prev_price = safe_float(df['close'].iloc[-2]) if len(df) > 1 else last_price
            change = last_price - prev_price

            stats_area.write(f"**{symbol}**  Price: {last_price:.4f}")
            stats_area.write(f"Change: {change:.4f}")
            stats_area.write(f"Volume: {int(df['volume'].iloc[-1])}")

            if signals:
                # Display signals and beep once per new signal burst
                stats_area.success(f"Signals: {signals}")
                # play beep
                st.audio(beep, format='audio/wav')

            # order buttons
            buy_col, sell_col = control_col.columns(2)
            if buy_col.button('Buy 1 (mock)'):
                order = place_order_mock('buy', 1, last_price)
                st.success(f"Mock Buy placed: {order}")
            if sell_col.button('Sell 1 (mock)'):
                order = place_order_mock('sell', 1, last_price)
                st.success(f"Mock Sell placed: {order}")

            # download snapshot
            download_col = control_col
            csv_bytes = df_to_csv_bytes(df.tail(1000))
            download_col.download_button('Download latest 1000 rows (CSV)', data=csv_bytes, file_name=f"{symbol}_snapshot.csv", mime='text/csv')

            # show order log
            control_col.markdown('### Order Log')
            if st.session_state.orders:
                orders_df = pd.DataFrame(st.session_state.orders)
                control_col.dataframe(orders_df.tail(10))
            else:
                control_col.write('No orders yet')

            # wait with small increments to allow stop button to react quickly
            slept = 0
            while slept < refresh_sec:
                time.sleep(0.5)
                slept += 0.5
                if not st.session_state.running:
                    break

        except Exception as e:
            st.error(f"Live loop error: {e}")
            st.session_state.running = False
            break

# ---------------------------
# Initial render and start
# ---------------------------

if history.empty:
    chart_area.info('No historical data loaded for this datasource/symbol.')
else:
    chart_area.plotly_chart(render_chart(history), use_container_width=True)
    control_col.markdown(f"### {symbol} — Latest Price: **{safe_float(history['close'].iloc[-1]):.4f}**")

if st.session_state.running:
    live_loop(history)

st.caption('Notes:\n- For production real-time data use your broker/exchange websocket and push ticks into the dataframe.\n- The Alpaca order example requires `alpaca_trade_api` and environment variables ALPACA_KEY/ALPACA_SECRET.\n- This app uses mock execution by default to avoid accidental trades.')
