"""
One-time setup script: creates the Databricks secret scope and stores the
Lakebase connection URL. Run this locally (with the Databricks CLI configured)
or from a notebook.

Usage:
    python setup_secrets.py
"""
from databricks.sdk import WorkspaceClient
from databricks.sdk.service import workspace
import getpass

w = WorkspaceClient()

scope = "database"
try:
    w.secrets.create_scope(scope=scope)
except Exception as exc:
    if "already exists" not in str(exc).lower():
        raise

w.secrets.put_secret(
    scope=scope,
    key="lakebase-url",
    string_value=getpass.getpass("Paste your Lakebase URL: ")
)

w.secrets.put_acl(
    scope=scope,
    principal="users",
    permission=workspace.AclPermission.READ,
)
