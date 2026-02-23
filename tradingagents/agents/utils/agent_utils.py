import re

from langchain_core.messages import HumanMessage, RemoveMessage

# Import tools from separate utility files
from tradingagents.agents.utils.core_stock_tools import (
    get_stock_data
)
from tradingagents.agents.utils.technical_indicators_tools import (
    get_indicators
)
from tradingagents.agents.utils.fundamental_data_tools import (
    get_fundamentals,
    get_balance_sheet,
    get_cashflow,
    get_income_statement
)
from tradingagents.agents.utils.news_data_tools import (
    get_news,
    get_insider_transactions,
    get_global_news
)

def strip_think_tags(text: str) -> str:
    """Remove <think>...</think> blocks and unwrap <answer>...</answer> tags from LLM output."""
    # Remove <think>...</think> and their content (including multiline)
    text = re.sub(r"<think>.*?</think>", "", text, flags=re.DOTALL)
    # Remove orphaned </think> tags (no matching <think>)
    text = re.sub(r"</think>", "", text)
    # Unwrap <answer>...</answer> — keep inner content
    text = re.sub(r"<answer>\s*", "", text)
    text = re.sub(r"\s*</answer>", "", text)
    # Clean up excessive blank lines left behind
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def create_msg_delete():
    def delete_messages(state):
        """Clear messages and add placeholder for Anthropic compatibility"""
        messages = state["messages"]

        # Remove all messages
        removal_operations = [RemoveMessage(id=m.id) for m in messages]

        # Add a minimal placeholder message
        placeholder = HumanMessage(content="Continue")

        return {"messages": removal_operations + [placeholder]}

    return delete_messages


        