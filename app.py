import streamlit as st
import yfinance as yf
import pandas as pd
import numpy as np
import plotly.graph_objects as go
from streamlit_autorefresh import st_autorefresh

# Auto refresh every 5 seconds
st_autorefresh(interval=5000, key="refresh")

st.set_page_config(page_title="NIFTY Live Auto Trading Dashboard", layout="wide")

st.title("📈 NIFTY REAL-TIME AUTO TRADING DASHBOARD")

# ------------------------------
# FETCH LIVE NIFTY DATA
# ------------------------------
ticker = "^NSEI"
period = "1d"
interval = "1m"

@st.cache_data(ttl=5)
def get_data():
    return yf.download(ticker, period=period, interval=interval)

df = get_data().dropna()

# ------------------------------
# SAFE VALUE EXTRACTION FUNCTION
# ------------------------------
def safe_value(v):
    if isinstance(v, pd.Series):
        v = v.iloc[0]
    return float(v)

# ------------------------------
# CURRENT PRICE
# ------------------------------
current_price = safe_value(df["Close"].iloc[-1])
st.metric("Current NIFTY Price", f"{current_price:.2f}")

# ------------------------------
# INDICATORS
# ------------------------------
df["SMA20"] = df["Close"].rolling(20).mean()
df["SMA50"] = df["Close"].rolling(50).mean()

# RSI function
def compute_rsi(data, window=14):
    delta = data.diff()
    up = delta.clip(lower=0)
    down = -1 * delta.clip(upper=0)
    ema_up = up.ewm(com=window - 1, adjust=False).mean()
    ema_down = down.ewm(com=window - 1, adjust=False).mean()
    rs = ema_up / ema_down
    return 100 - (100 / (1 + rs))

df["RSI"] = compute_rsi(df["Close"])

# MACD
df["EMA12"] = df["Close"].ewm(span=12, adjust=False).mean()
df["EMA26"] = df["Close"].ewm(span=26, adjust=False).mean()
df["MACD"] = df["EMA12"] - df["EMA26"]
df["Signal"] = df["MACD"].ewm(span=9, adjust=False).mean()

# ------------------------------
# EXTRACT INDICATOR VALUES SAFELY
# ------------------------------
rsi_val = safe_value(df["RSI"].iloc[-1])
close_val = safe_value(df["Close"].iloc[-1])
sma20_val = safe_value(df["SMA20"].iloc[-1])
macd_val = safe_value(df["MACD"].iloc[-1])
signal_line_val = safe_value(df["Signal"].iloc[-1])

# ------------------------------
# CANDLESTICK CHART
# ------------------------------
fig = go.Figure()
fig.add_trace(go.Candlestick(
    x=df.index,
    open=df['Open'],
    high=df['High'],
    low=df['Low'],
    close=df['Close'],
    name="Market Data"
))

fig.add_trace(go.Scatter(x=df.index, y=df["SMA20"], line=dict(color="blue"), name="SMA20"))
fig.add_trace(go.Scatter(x=df.index, y=df["SMA50"], line=dict(color="orange"), name="SMA50"))

fig.update_layout(
    title="NIFTY Live Candlestick Chart (Auto Updates Every 5 Seconds)",
    xaxis_rangeslider_visible=False,
    height=500
)

st.plotly_chart(fig, use_container_width=True)

# ------------------------------
# BUY / SELL SIGNAL LOGIC
# ------------------------------
signal = "WAIT ⚪"

if rsi_val < 30 and close_val > sma20_val:
    signal = "BUY 📘"
elif rsi_val > 70 and close_val < sma20_val:
    signal = "SELL 🔴"

st.subheader("📌 Trading Signal (Auto-Updated)")
st.success(f"Signal: {signal}")

# ------------------------------
# INDICATOR METRICS
# ------------------------------
col1, col2, col3 = st.columns(3)
col1.metric("RSI", f"{rsi_val:.2f}")
col2.metric("MACD", f"{macd_val:.2f}")
col3.metric("Signal Line", f"{signal_line_val:.2f}")
