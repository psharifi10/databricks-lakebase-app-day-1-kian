"""
Databricks App boilerplate:
- Serves a small Flask API
- Reads/writes to Lakebase (Databricks-managed Postgres) via lakebase.py

Run locally:
    python app.py
Deploy as a Databricks App using app.yaml.
"""

import logging
import os

from databricks.sdk import WorkspaceClient
from flask import Flask, jsonify, render_template, request

import lakebase

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("support-ticket-app")

app = Flask(__name__)
_w = WorkspaceClient()

TICKETS_TABLE_NAME = os.environ.get("TICKETS_TABLE_NAME", "tickets")
TICKET_MESSAGES_TABLE_NAME = os.environ.get("TICKET_MESSAGES_TABLE_NAME", "ticket_messages")

TICKET_STATUSES = ("open", "in_progress", "resolved")
TICKET_PRIORITIES = ("low", "medium", "high")


def ensure_ticket_tables():
    """Create the tickets and ticket_messages tables in Lakebase."""
    lakebase.run_write(
        f"""
        CREATE TABLE IF NOT EXISTS {TICKETS_TABLE_NAME} (
            ticket_id SERIAL PRIMARY KEY,
            title TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'open',
            priority TEXT NOT NULL DEFAULT 'medium',
            created_by TEXT NOT NULL,
            created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
            CONSTRAINT tickets_status_check CHECK (status IN ('open', 'in_progress', 'resolved')),
            CONSTRAINT tickets_priority_check CHECK (priority IN ('low', 'medium', 'high'))
        )
        """
    )
    lakebase.run_write(
        f"""
        CREATE TABLE IF NOT EXISTS {TICKET_MESSAGES_TABLE_NAME} (
            message_id SERIAL PRIMARY KEY,
            ticket_id INTEGER NOT NULL REFERENCES {TICKETS_TABLE_NAME}(ticket_id) ON DELETE CASCADE,
            message_text TEXT NOT NULL,
            author TEXT NOT NULL,
            created_at TIMESTAMPTZ NOT NULL DEFAULT now()
        )
        """
    )


def seed_sample_tickets():
    """Seed sample tickets and messages without creating duplicates."""
    lakebase.run_write(
        f"""
        INSERT INTO {TICKETS_TABLE_NAME} (ticket_id, title, status, priority, created_by, created_at)
        VALUES
            (1, 'New user cannot access app', 'open', 'high', 'alice@example.com', now()),
            (2, 'Invoice PDF generation is failing', 'in_progress', 'medium', 'bob@example.com', now()),
            (3, 'Request for dataset access', 'resolved', 'low', 'charlie@example.com', now())
        ON CONFLICT (ticket_id) DO NOTHING
        """
    )
    lakebase.run_write(
        f"""
        INSERT INTO {TICKET_MESSAGES_TABLE_NAME} (message_id, ticket_id, message_text, author, created_at)
        VALUES
            (1, 1, 'I am unable to log into the support portal with my normal credentials.', 'alice@example.com', now()),
            (2, 1, 'Please verify that the account is active and not locked.', 'support@example.com', now()),
            (3, 2, 'When I try to download the invoice PDF, I get a server error.', 'bob@example.com', now()),
            (4, 2, 'We are investigating the PDF service and will update you soon.', 'support@example.com', now()),
            (5, 3, 'I need access to the sales dataset for an analysis project.', 'charlie@example.com', now()),
            (6, 3, 'Access has been granted and you should now be able to query the dataset.', 'support@example.com', now())
        ON CONFLICT (message_id) DO NOTHING
        """
    )
    lakebase.run_write(
        f"""
        SELECT setval(
            pg_get_serial_sequence('{TICKETS_TABLE_NAME}', 'ticket_id'),
            COALESCE((SELECT MAX(ticket_id) FROM {TICKETS_TABLE_NAME}), 1),
            true
        )
        """
    )
    lakebase.run_write(
        f"""
        SELECT setval(
            pg_get_serial_sequence('{TICKET_MESSAGES_TABLE_NAME}', 'message_id'),
            COALESCE((SELECT MAX(message_id) FROM {TICKET_MESSAGES_TABLE_NAME}), 1),
            true
        )
        """
    )


def initialize_ticket_schema():
    ensure_ticket_tables()
    seed_sample_tickets()


initialize_ticket_schema()


def _current_user_email() -> str:
    """Resolve the current user's email for local dev or Databricks deployment."""
    header_email = request.headers.get("X-Forwarded-Email")
    if header_email:
        return header_email
    return _w.current_user.me().user_name


@app.route("/healthz")
def healthz():
    return jsonify({"status": "ok"})


@app.errorhandler(Exception)
def handle_exception(err):
    logger.exception("Unhandled exception while processing request")
    status_code = getattr(err, "code", 500)
    if not isinstance(status_code, int):
        status_code = 500
    return jsonify({"error": str(err)}), status_code


@app.route("/")
def index():
    return render_template("index.html")


@app.route("/tickets")
def list_tickets():
    status = request.args.get("status")
    query = f"SELECT ticket_id, title, status, priority, created_by, created_at FROM {TICKETS_TABLE_NAME}"
    params = []
    if status:
        if status not in TICKET_STATUSES:
            return jsonify({"error": f"Invalid status filter: {status}"}), 400
        query += " WHERE status = %s"
        params.append(status)
    query += " ORDER BY created_at DESC"
    rows = lakebase.run_query(query, tuple(params) if params else None)
    return jsonify(rows)


@app.route("/tickets", methods=["POST"])
def create_ticket():
    payload = request.get_json(silent=True) or {}
    title = (payload.get("title") or "").strip()
    priority = (payload.get("priority") or "medium").strip().lower()
    created_by = _current_user_email()
    if not title:
        return jsonify({"error": "Ticket title is required."}), 400
    if priority not in TICKET_PRIORITIES:
        return jsonify({"error": f"Invalid priority: {priority}."}), 400
    with lakebase.get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                f"""
                INSERT INTO {TICKETS_TABLE_NAME} (title, status, priority, created_by)
                VALUES (%s, 'open', %s, %s)
                RETURNING ticket_id, title, status, priority, created_by, created_at
                """,
                (title, priority, created_by),
            )
            ticket = cur.fetchone()
            conn.commit()
    return jsonify(ticket), 201


@app.route("/tickets/<int:ticket_id>/messages")
def get_ticket_messages(ticket_id):
    rows = lakebase.run_query(
        f"SELECT message_id, ticket_id, message_text, author, created_at FROM {TICKET_MESSAGES_TABLE_NAME} "
        f"WHERE ticket_id = %s ORDER BY created_at ASC",
        (ticket_id,),
    )
    return jsonify(rows)


@app.route("/tickets/<int:ticket_id>/messages", methods=["POST"])
def add_ticket_message(ticket_id):
    payload = request.get_json(silent=True) or {}
    message_text = (payload.get("message_text") or "").strip()
    author = _current_user_email()
    if not message_text:
        return jsonify({"error": "Message text is required."}), 400
    with lakebase.get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                f"SELECT ticket_id FROM {TICKETS_TABLE_NAME} WHERE ticket_id = %s",
                (ticket_id,),
            )
            if cur.fetchone() is None:
                return jsonify({"error": "Ticket not found."}), 404
            cur.execute(
                f"""
                INSERT INTO {TICKET_MESSAGES_TABLE_NAME} (ticket_id, message_text, author)
                VALUES (%s, %s, %s)
                RETURNING message_id, ticket_id, message_text, author, created_at
                """,
                (ticket_id, message_text, author),
            )
            message = cur.fetchone()
            conn.commit()
    return jsonify(message), 201


@app.route("/tickets/<int:ticket_id>/status", methods=["POST", "PATCH"])
def update_ticket_status(ticket_id):
    payload = request.get_json(silent=True) or {}
    status = (payload.get("status") or "").strip().lower()
    if status not in TICKET_STATUSES:
        return jsonify({"error": f"Invalid status: {status}."}), 400
    with lakebase.get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                f"SELECT ticket_id FROM {TICKETS_TABLE_NAME} WHERE ticket_id = %s",
                (ticket_id,),
            )
            if cur.fetchone() is None:
                return jsonify({"error": "Ticket not found."}), 404
            cur.execute(
                f"""
                UPDATE {TICKETS_TABLE_NAME}
                SET status = %s
                WHERE ticket_id = %s
                RETURNING ticket_id, title, status, priority, created_by, created_at
                """,
                (status, ticket_id),
            )
            ticket = cur.fetchone()
            conn.commit()
    return jsonify(ticket)


@app.route("/tickets/stats")
def ticket_stats():
    rows = lakebase.run_query(
        f"SELECT status, COUNT(*) AS count FROM {TICKETS_TABLE_NAME} GROUP BY status ORDER BY status"
    )
    return jsonify(rows)


if __name__ == '__main__':
    host = os.getenv('FLASK_RUN_HOST', '0.0.0.0')
    port = int(os.getenv('FLASK_RUN_PORT', 8000))
    app.run(debug=True, host=host, port=port)
    print(f"Flask app running on http://{host}:{port}")