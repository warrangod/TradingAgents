from datetime import datetime, timedelta

from langchain_core.prompts import ChatPromptTemplate, MessagesPlaceholder

from tradingagents.agents.utils.agent_utils import get_news, strip_think_tags


def _prefetch_social_data(ticker, current_date):
    """Fetch company news (proxy for social sentiment) without tool calling."""
    start_date = (
        datetime.strptime(current_date, "%Y-%m-%d") - timedelta(days=7)
    ).strftime("%Y-%m-%d")

    try:
        news_data = get_news.invoke(
            {"ticker": ticker, "start_date": start_date, "end_date": current_date}
        )
        return f"### Company News & Social Sentiment for {ticker}\n{news_data}"
    except Exception:
        return f"### Company News & Social Sentiment for {ticker}\nNo data available."


SYSTEM_MESSAGE = (
    "You are a social media and company specific news researcher/analyst tasked with"
    " analyzing social media posts, recent company news, and public sentiment for a"
    " specific company over the past week. Your objective is to write a comprehensive"
    " long report detailing your analysis, insights, and implications for traders and"
    " investors on this company's current state after looking at social media and what"
    " people are saying about that company, analyzing sentiment data, and looking at"
    " recent company news. Do not simply state the trends are mixed, provide detailed"
    " and finegrained analysis and insights that may help traders make decisions."
    " Make sure to append a Markdown table at the end of the report to organize key"
    " points in the report, organized and easy to read."
)

TOOL_SYSTEM_MESSAGE = (
    "You are a social media and company specific news researcher/analyst tasked with"
    " analyzing social media posts, recent company news, and public sentiment for a"
    " specific company over the past week. You will be given a company's name your"
    " objective is to write a comprehensive long report detailing your analysis, insights,"
    " and implications for traders and investors on this company's current state after"
    " looking at social media and what people are saying about that company, analyzing"
    " sentiment data of what people feel each day about the company, and looking at recent"
    " company news. Use the get_news(query, start_date, end_date) tool to search for"
    " company-specific news and social media discussions. Try to look at all sources"
    " possible from social media to sentiment to news. Do not simply state the trends are"
    " mixed, provide detailed and finegrained analysis and insights that may help traders"
    " make decisions."
    " Make sure to append a Markdown table at the end of the report to organize key"
    " points in the report, organized and easy to read."
)


def create_social_media_analyst(llm):
    def social_media_analyst_node(state):
        current_date = state["trade_date"]
        ticker = state["company_of_interest"]

        tools = [get_news]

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
                        "For your reference, the current date is {current_date}. The current company we want to analyze is {ticker}",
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

            return {"messages": [result], "sentiment_report": report}
        except Exception:
            pass

        # --- Fallback: pre-fetch data, no tool calling ---
        data = _prefetch_social_data(ticker, current_date)

        prefetch_prompt = ChatPromptTemplate.from_messages(
            [
                (
                    "system",
                    "{system_message}\n\nFor your reference, the current date is {current_date}."
                    " The current company we want to analyze is {ticker}.\n\n"
                    "## Pre-fetched Social & News Data\n{data}",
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

        return {"messages": [result], "sentiment_report": report}

    return social_media_analyst_node
