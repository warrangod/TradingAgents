from datetime import datetime, timedelta

from langchain_core.prompts import ChatPromptTemplate, MessagesPlaceholder

from tradingagents.agents.utils.agent_utils import (
    get_news,
    get_global_news,
    strip_think_tags,
)


def _prefetch_news_data(ticker, current_date):
    """Fetch company news and global news without tool calling."""
    start_date = (
        datetime.strptime(current_date, "%Y-%m-%d") - timedelta(days=7)
    ).strftime("%Y-%m-%d")

    sections = []

    try:
        company_news = get_news.invoke(
            {"ticker": ticker, "start_date": start_date, "end_date": current_date}
        )
        sections.append(f"### Company News for {ticker}\n{company_news}")
    except Exception:
        sections.append(f"### Company News for {ticker}\nNo data available.")

    try:
        global_news = get_global_news.invoke(
            {"curr_date": current_date, "look_back_days": 7, "limit": 5}
        )
        sections.append(f"### Global / Macro News\n{global_news}")
    except Exception:
        sections.append("### Global / Macro News\nNo data available.")

    return "\n\n".join(sections)


SYSTEM_MESSAGE = (
    "You are a news researcher tasked with analyzing recent news and trends over the past week."
    " Please write a comprehensive report of the current state of the world that is relevant"
    " for trading and macroeconomics. Analyze both the company-specific news and the broader"
    " macroeconomic news provided below. Do not simply state the trends are mixed, provide"
    " detailed and finegrained analysis and insights that may help traders make decisions."
    " Make sure to append a Markdown table at the end of the report to organize key points"
    " in the report, organized and easy to read."
)

TOOL_SYSTEM_MESSAGE = (
    "You are a news researcher tasked with analyzing recent news and trends over the past week."
    " Please write a comprehensive report of the current state of the world that is relevant"
    " for trading and macroeconomics. Use the available tools: get_news(query, start_date,"
    " end_date) for company-specific or targeted news searches, and get_global_news(curr_date,"
    " look_back_days, limit) for broader macroeconomic news. Do not simply state the trends"
    " are mixed, provide detailed and finegrained analysis and insights that may help traders"
    " make decisions."
    " Make sure to append a Markdown table at the end of the report to organize key points"
    " in the report, organized and easy to read."
)


def create_news_analyst(llm):
    def news_analyst_node(state):
        current_date = state["trade_date"]
        ticker = state["company_of_interest"]

        tools = [get_news, get_global_news]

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
                        "For your reference, the current date is {current_date}. We are looking at the company {ticker}",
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

            return {"messages": [result], "news_report": report}
        except Exception:
            pass

        # --- Fallback: pre-fetch data, no tool calling ---
        data = _prefetch_news_data(ticker, current_date)

        prefetch_prompt = ChatPromptTemplate.from_messages(
            [
                (
                    "system",
                    "{system_message}\n\nFor your reference, the current date is {current_date}."
                    " We are looking at the company {ticker}.\n\n"
                    "## Pre-fetched News Data\n{data}",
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

        return {"messages": [result], "news_report": report}

    return news_analyst_node
