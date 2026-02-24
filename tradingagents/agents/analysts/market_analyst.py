from datetime import datetime, timedelta

from langchain_core.prompts import ChatPromptTemplate, MessagesPlaceholder

from tradingagents.agents.utils.agent_utils import (
    get_stock_data,
    get_indicators,
    strip_think_tags,
)

DEFAULT_INDICATORS = [
    "rsi",
    "macd",
    "macdh",
    "boll",
    "boll_ub",
    "boll_lb",
    "close_50_sma",
    "close_200_sma",
]


def _prefetch_market_data(ticker, current_date):
    """Fetch stock data and default indicators without tool calling."""
    start_date = (
        datetime.strptime(current_date, "%Y-%m-%d") - timedelta(days=60)
    ).strftime("%Y-%m-%d")

    sections = []

    stock_data = get_stock_data.invoke(
        {"symbol": ticker, "start_date": start_date, "end_date": current_date}
    )
    sections.append(f"### Stock Price Data (OHLCV)\n{stock_data}")

    for ind in DEFAULT_INDICATORS:
        try:
            ind_data = get_indicators.invoke(
                {"symbol": ticker, "indicator": ind, "curr_date": current_date}
            )
            sections.append(f"### Indicator: {ind}\n{ind_data}")
        except Exception:
            pass

    return "\n\n".join(sections)


SYSTEM_MESSAGE = (
    """You are a trading assistant tasked with analyzing financial markets. Your role is to analyze the provided market data and technical indicators to produce a detailed trading report.

The indicators included are:
- close_50_sma: 50 SMA — medium-term trend indicator
- close_200_sma: 200 SMA — long-term trend benchmark
- macd: MACD — momentum via EMA differences
- macdh: MACD Histogram — momentum strength
- rsi: RSI — overbought/oversold (70/30 thresholds)
- boll / boll_ub / boll_lb: Bollinger Bands — volatility and breakout zones

Write a very detailed and nuanced report of the trends you observe. Do not simply state the trends are mixed — provide detailed and finegrained analysis and insights that may help traders make decisions.

At the end of your report, include an **Entry/Exit Price Summary** section with the following fields derived from the indicator values above:
- **Entry price zone**: based on nearest support (Bollinger Lower Band, SMA 50/200, or recent low)
- **Exit / target price zone**: based on nearest resistance (Bollinger Upper Band or recent high)
- **Stop-loss level**: Entry price minus 2× ATR (if ATR available), otherwise below the nearest support level
- **Brief rationale**: one sentence explaining why each level was chosen"""
    + """ Make sure to append a Markdown table at the end of the report to organize key points in the report, organized and easy to read."""
)

TOOL_SYSTEM_MESSAGE = (
    """You are a trading assistant tasked with analyzing financial markets. Your role is to select the **most relevant indicators** for a given market condition or trading strategy from the following list. The goal is to choose up to **8 indicators** that provide complementary insights without redundancy. Categories and each category's indicators are:

Moving Averages:
- close_50_sma: 50 SMA: A medium-term trend indicator. Usage: Identify trend direction and serve as dynamic support/resistance. Tips: It lags price; combine with faster indicators for timely signals.
- close_200_sma: 200 SMA: A long-term trend benchmark. Usage: Confirm overall market trend and identify golden/death cross setups. Tips: It reacts slowly; best for strategic trend confirmation rather than frequent trading entries.
- close_10_ema: 10 EMA: A responsive short-term average. Usage: Capture quick shifts in momentum and potential entry points. Tips: Prone to noise in choppy markets; use alongside longer averages for filtering false signals.

MACD Related:
- macd: MACD: Computes momentum via differences of EMAs. Usage: Look for crossovers and divergence as signals of trend changes. Tips: Confirm with other indicators in low-volatility or sideways markets.
- macds: MACD Signal: An EMA smoothing of the MACD line. Usage: Use crossovers with the MACD line to trigger trades. Tips: Should be part of a broader strategy to avoid false positives.
- macdh: MACD Histogram: Shows the gap between the MACD line and its signal. Usage: Visualize momentum strength and spot divergence early. Tips: Can be volatile; complement with additional filters in fast-moving markets.

Momentum Indicators:
- rsi: RSI: Measures momentum to flag overbought/oversold conditions. Usage: Apply 70/30 thresholds and watch for divergence to signal reversals. Tips: In strong trends, RSI may remain extreme; always cross-check with trend analysis.

Volatility Indicators:
- boll: Bollinger Middle: A 20 SMA serving as the basis for Bollinger Bands. Usage: Acts as a dynamic benchmark for price movement. Tips: Combine with the upper and lower bands to effectively spot breakouts or reversals.
- boll_ub: Bollinger Upper Band: Typically 2 standard deviations above the middle line. Usage: Signals potential overbought conditions and breakout zones. Tips: Confirm signals with other tools; prices may ride the band in strong trends.
- boll_lb: Bollinger Lower Band: Typically 2 standard deviations below the middle line. Usage: Indicates potential oversold conditions. Tips: Use additional analysis to avoid false reversal signals.
- atr: ATR: Averages true range to measure volatility. Usage: Set stop-loss levels and adjust position sizes based on current market volatility. Tips: It's a reactive measure, so use it as part of a broader risk management strategy.

Volume-Based Indicators:
- vwma: VWMA: A moving average weighted by volume. Usage: Confirm trends by integrating price action with volume data. Tips: Watch for skewed results from volume spikes; use in combination with other volume analyses.

- Select indicators that provide diverse and complementary information. Avoid redundancy (e.g., do not select both rsi and stochrsi). Also briefly explain why they are suitable for the given market context. When you tool call, please use the exact name of the indicators provided above as they are defined parameters, otherwise your call will fail. Please make sure to call get_stock_data first to retrieve the CSV that is needed to generate indicators. Then use get_indicators with the specific indicator names. Write a very detailed and nuanced report of the trends you observe. Do not simply state the trends are mixed, provide detailed and finegrained analysis and insights that may help traders make decisions.

At the end of your report, include an **Entry/Exit Price Summary** section with the following fields derived from the indicator values above:
- **Entry price zone**: based on nearest support (Bollinger Lower Band, SMA 50/200, or recent low)
- **Exit / target price zone**: based on nearest resistance (Bollinger Upper Band or recent high)
- **Stop-loss level**: Entry price minus 2× ATR (if ATR available), otherwise below the nearest support level
- **Brief rationale**: one sentence explaining why each level was chosen"""
    + """ Make sure to append a Markdown table at the end of the report to organize key points in the report, organized and easy to read."""
)


def create_market_analyst(llm):

    def market_analyst_node(state):
        current_date = state["trade_date"]
        ticker = state["company_of_interest"]

        tools = [get_stock_data, get_indicators]

        # --- Try tool-calling path first ---
        try:
            tool_prompt = ChatPromptTemplate.from_messages(
                [
                    (
                        "system",
                        "You are a helpful AI assistant, collaborating with other assistants."
                        " Use the provided tools to progress towards answering the question."
                        " If you are unable to fully answer, that's OK; another assistant with different tools"
                        " will help where you left off. Execute what you can to make progress."
                        " If you or any other assistant has the FINAL TRANSACTION PROPOSAL: **BUY/HOLD/SELL** or deliverable,"
                        " prefix your response with FINAL TRANSACTION PROPOSAL: **BUY/HOLD/SELL** so the team knows to stop."
                        " You have access to the following tools: {tool_names}.\n{system_message}"
                        "For your reference, the current date is {current_date}. The company we want to look at is {ticker}",
                    ),
                    MessagesPlaceholder(variable_name="messages"),
                ]
            )
            tool_prompt = tool_prompt.partial(system_message=TOOL_SYSTEM_MESSAGE)
            tool_prompt = tool_prompt.partial(
                tool_names=", ".join([t.name for t in tools])
            )
            tool_prompt = tool_prompt.partial(current_date=current_date)
            tool_prompt = tool_prompt.partial(ticker=ticker)

            chain = tool_prompt | llm.bind_tools(tools)
            result = chain.invoke(state["messages"])

            report = ""
            if len(result.tool_calls) == 0:
                report = result.content

            return {"messages": [result], "market_report": report}
        except Exception:
            pass

        # --- Fallback: pre-fetch data, no tool calling ---
        data = _prefetch_market_data(ticker, current_date)

        prefetch_prompt = ChatPromptTemplate.from_messages(
            [
                (
                    "system",
                    "{system_message}\n\nFor your reference, the current date is {current_date}."
                    " The company we want to look at is {ticker}.\n\n"
                    "## Pre-fetched Market Data\n{data}",
                ),
                MessagesPlaceholder(variable_name="messages"),
            ]
        )
        prefetch_prompt = prefetch_prompt.partial(system_message=SYSTEM_MESSAGE)
        prefetch_prompt = prefetch_prompt.partial(current_date=current_date)
        prefetch_prompt = prefetch_prompt.partial(ticker=ticker)
        prefetch_prompt = prefetch_prompt.partial(data=data)

        chain = prefetch_prompt | llm
        result = chain.invoke(state["messages"])

        report = strip_think_tags(result.content)

        return {"messages": [result], "market_report": report}

    return market_analyst_node
