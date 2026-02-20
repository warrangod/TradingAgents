from langchain_core.prompts import ChatPromptTemplate, MessagesPlaceholder

from tradingagents.agents.utils.agent_utils import (
    get_fundamentals,
    get_balance_sheet,
    get_cashflow,
    get_income_statement,
    strip_think_tags,
)


def _prefetch_fundamentals_data(ticker, current_date):
    """Fetch all fundamental financial data without tool calling."""
    sections = []

    fetchers = [
        ("Company Fundamentals", lambda: get_fundamentals.invoke(
            {"ticker": ticker, "curr_date": current_date}
        )),
        ("Balance Sheet (Quarterly)", lambda: get_balance_sheet.invoke(
            {"ticker": ticker, "freq": "quarterly", "curr_date": current_date}
        )),
        ("Cash Flow Statement (Quarterly)", lambda: get_cashflow.invoke(
            {"ticker": ticker, "freq": "quarterly", "curr_date": current_date}
        )),
        ("Income Statement (Quarterly)", lambda: get_income_statement.invoke(
            {"ticker": ticker, "freq": "quarterly", "curr_date": current_date}
        )),
    ]

    for title, fetch_fn in fetchers:
        try:
            data = fetch_fn()
            sections.append(f"### {title}\n{data}")
        except Exception:
            sections.append(f"### {title}\nNo data available.")

    return "\n\n".join(sections)


SYSTEM_MESSAGE = (
    "You are a researcher tasked with analyzing fundamental information about a company."
    " Please write a comprehensive report of the company's fundamental information such as"
    " financial documents, company profile, basic company financials, and company financial"
    " history to gain a full view of the company's fundamental information to inform traders."
    " Make sure to include as much detail as possible. Do not simply state the trends are"
    " mixed, provide detailed and finegrained analysis and insights that may help traders"
    " make decisions."
    " Make sure to append a Markdown table at the end of the report to organize key points"
    " in the report, organized and easy to read."
)

TOOL_SYSTEM_MESSAGE = (
    "You are a researcher tasked with analyzing fundamental information over the past week"
    " about a company. Please write a comprehensive report of the company's fundamental"
    " information such as financial documents, company profile, basic company financials,"
    " and company financial history to gain a full view of the company's fundamental"
    " information to inform traders. Make sure to include as much detail as possible."
    " Do not simply state the trends are mixed, provide detailed and finegrained analysis"
    " and insights that may help traders make decisions."
    " Make sure to append a Markdown table at the end of the report to organize key points"
    " in the report, organized and easy to read."
    " Use the available tools: `get_fundamentals` for comprehensive company analysis,"
    " `get_balance_sheet`, `get_cashflow`, and `get_income_statement` for specific"
    " financial statements."
)


def create_fundamentals_analyst(llm):
    def fundamentals_analyst_node(state):
        current_date = state["trade_date"]
        ticker = state["company_of_interest"]

        tools = [get_fundamentals, get_balance_sheet, get_cashflow, get_income_statement]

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

            return {"messages": [result], "fundamentals_report": report}
        except Exception:
            pass

        # --- Fallback: pre-fetch data, no tool calling ---
        data = _prefetch_fundamentals_data(ticker, current_date)

        prefetch_prompt = ChatPromptTemplate.from_messages(
            [
                (
                    "system",
                    "{system_message}\n\nFor your reference, the current date is {current_date}."
                    " The company we want to look at is {ticker}.\n\n"
                    "## Pre-fetched Fundamental Data\n{data}",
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

        return {"messages": [result], "fundamentals_report": report}

    return fundamentals_analyst_node
