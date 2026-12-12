"""Typed LangGraph AgentState and SQLite conversation thread persistence."""

import json
import sqlite3
from typing import Any, Dict, List, Optional, TypedDict
from pc2_ai.app.config import get_ai_settings


class AgentState(TypedDict, total=False):
    session_id: str
    run_id: str
    user_query: str
    history: List[Dict[str, str]]
    context_overrides: Dict[str, Any]
    use_kg: bool
    use_rag: bool
    use_tools: bool

    # Extracted entities & routing
    intent: str
    export_country: Optional[str]
    import_country: Optional[str]
    import_jurisdiction: Optional[str]
    product_name: Optional[str]
    hs_code: Optional[str]
    bom_id: Optional[str]
    assessment_date: Optional[str]
    entity_names: List[str]
    validation_errors: List[str]
    needs_clarification: bool

    # Retrieved evidence & tool outputs
    restrictions_data: Dict[str, Any]
    sanctions_hits: List[Dict[str, Any]]
    kg_data: Dict[str, Any]
    rag_chunks: List[Dict[str, Any]]
    agreements: List[Dict[str, Any]]
    psr_rules: List[Dict[str, Any]]
    tariff_data: Dict[str, Any]
    bom_data: Optional[Dict[str, Any]]
    inline_bom_payload: Optional[Dict[str, Any]]
    trade_decision: Optional[Dict[str, Any]]
    alternative_sourcing: List[Dict[str, Any]]

    # Audit & response
    decision_trace: List[Dict[str, Any]]
    validation_audit: Optional[Dict[str, Any]]
    answer_markdown: str
    model_used: str
    error: Optional[str]


class ConversationStore:
    """Persists multi-turn conversation messages and context per session_id in SQLite."""

    def __init__(self) -> None:
        self.db_path = get_ai_settings().db_path
        self._init_db()

    def _init_db(self) -> None:
        with sqlite3.connect(self.db_path) as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS ai_conversations (
                    session_id TEXT PRIMARY KEY,
                    context_json TEXT DEFAULT '{}',
                    updated_at TEXT DEFAULT CURRENT_TIMESTAMP
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS ai_messages (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    session_id TEXT NOT NULL,
                    role TEXT NOT NULL,
                    content TEXT NOT NULL,
                    structured_json TEXT,
                    created_at TEXT DEFAULT CURRENT_TIMESTAMP
                )
                """
            )
            conn.commit()

    def get_session(self, session_id: str) -> Dict[str, Any]:
        with sqlite3.connect(self.db_path) as conn:
            conn.row_factory = sqlite3.Row
            srow = conn.execute("SELECT context_json FROM ai_conversations WHERE session_id = ?", (session_id,)).fetchone()
            msgs = conn.execute(
                "SELECT role, content, structured_json, created_at FROM ai_messages WHERE session_id = ? ORDER BY id ASC",
                (session_id,),
            ).fetchall()
        ctx = json.loads(srow["context_json"]) if srow and srow["context_json"] else {}
        return {
            "session_id": session_id,
            "context": ctx,
            "messages": [
                {
                    "role": m["role"],
                    "content": m["content"],
                    "structured": json.loads(m["structured_json"]) if m["structured_json"] else None,
                    "created_at": m["created_at"],
                }
                for m in msgs
            ],
        }

    def append_turn(
        self,
        session_id: str,
        user_msg: str,
        assistant_msg: str,
        context: Dict[str, Any],
        structured: Optional[Dict[str, Any]] = None,
    ) -> None:
        with sqlite3.connect(self.db_path) as conn:
            conn.execute(
                "INSERT OR REPLACE INTO ai_conversations (session_id, context_json, updated_at) VALUES (?, ?, CURRENT_TIMESTAMP)",
                (session_id, json.dumps(context)),
            )
            conn.execute(
                "INSERT INTO ai_messages (session_id, role, content) VALUES (?, 'user', ?)",
                (session_id, user_msg),
            )
            conn.execute(
                "INSERT INTO ai_messages (session_id, role, content, structured_json) VALUES (?, 'assistant', ?, ?)",
                (session_id, assistant_msg, json.dumps(structured) if structured else None),
            )
            conn.commit()
