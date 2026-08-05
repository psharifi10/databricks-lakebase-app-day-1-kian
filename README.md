# Support Ticket + Lakebase Databricks App

A minimal Databricks App that:
- Connects to **Lakebase** (Databricks-managed Postgres) using a single `LAKEBASE_URL` secret
- Seeds a simple support-ticket schema (`tickets`, `ticket_messages`)
- Serves a Flask UI for creating tickets, viewing messages, and updating status
- Keeps ticket data in Lakebase without exposing database credentials in the browser

## Files

- `app.py` - Flask app and support-ticket routes
- `lakebase.py` - Lakebase connection helper using `LAKEBASE_URL` or Databricks secrets
- `setup_secrets.py` - One-time setup script to store the Lakebase connection URL in Databricks secrets
- `app.yaml` - Databricks App deployment config (command + env vars)
- `templates/index.html` - frontend ticket dashboard

## Step-by-step setup

### 1. Create a Lakebase instance and native-password role

1. In Databricks, open **Catalog** and select the **Lakebase** tab.
2. Create a new Lakebase instance.
   - Give it a name such as `support-ticket-db`.
   - Choose the capacity/region and create the instance.
3. Open the instance and go to **Roles & Databases** (or **Permissions** / **Roles**).
4. Enable **native password authentication** if needed.
5. Create a new Postgres role with password authentication.
6. Copy the generated Postgres connection URL. It should look like:

   ```
   postgresql://<role>:<password>@<host>.database.cloud.databricks.com:5432/databricks_postgres?sslmode=require
   ```

### 2. Store the Lakebase URL as a secret

Run this once in a Databricks notebook or terminal connected to your workspace:

```bash
python setup_secrets.py
```

This prompts for the Lakebase connection URL and stores it in the `database/lakebase-url` secret scope.

### 3. Configure local development

Create a local `.env` file with:

```bash
cat > .env <<'EOF'
LAKEBASE_URL=postgresql://<role>:<password>@<host>.database.cloud.databricks.com:5432/databricks_postgres?sslmode=require
EOF
```

### 4. Install dependencies

```bash
pip install -r requirements.txt
```

### 5. Run locally

```bash
python app.py
```

Open `http://127.0.0.1:8000` to use the support-ticket dashboard.

## Endpoints

- `GET /` - render the ticket dashboard
- `GET /healthz` - health check
- `GET /tickets` - list tickets (optional `status` query)
- `POST /tickets` - create a ticket
- `GET /tickets/<ticket_id>/messages` - read ticket messages
- `POST /tickets/<ticket_id>/messages` - add a message
- `PATCH /tickets/<ticket_id>/status` - update ticket status
- `GET /tickets/stats` - ticket counts by status

## Deployment

`app.yaml` is configured to use the `database` secret scope and the `lakebase-url` key. Deploy the app from a Databricks Git folder or Apps UI, and the app will securely read the Lakebase URL from secrets.

## Notes

- Local development uses `LAKEBASE_URL` from `.env`.
- Databricks deployment fetches `LAKEBASE_URL` from the configured secret scope when the environment variable is not set.
- The app seeds example tickets and messages on startup in an idempotent way.
