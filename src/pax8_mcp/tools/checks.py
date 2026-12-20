"""Pax8 Partner GET checks. Never return raw financial or personal records."""

import json
import re
from typing import Annotated
from pydantic import Field

ID = re.compile("[A-Fa-f0-9]{8}-(?:[A-Fa-f0-9]{4}-){3}[A-Fa-f0-9]{12}")
Page = Annotated[int, Field(ge=0, le=10000, strict=True)]
READ = {"readOnlyHint": True, "destructiveHint": False, "idempotentHint": True}


def reject(code):
    return json.dumps({"error": {"code": code, "retryable": False}})


def bounded(rows, limit=10000):
    if (
        not isinstance(rows, list)
        or len(rows) > limit
        or not all(isinstance(r, dict) for r in rows)
    ):
        raise ValueError
    return rows


def register(mcp, client_factory, *, check_grant=None):
    def tool(category, gated=False):
        return mcp.tool(
            annotations=READ,
            meta={"category": category, "tags": ["pax8", category], "requiresExplicitGrant": gated},
        )

    async def check(group, record_id, page, parent=None):
        if not ID.fullmatch(record_id) or parent is not None and not ID.fullmatch(parent):
            return reject("invalid_argument")
        client = client_factory()
        if client is None:
            return reject("not_configured")
        base = "/" + group
        if group == "contacts":
            base = f"/companies/{parent}/contacts"
        if group == "usage-summaries":
            base = f"/subscriptions/{parent}/usage-summaries"
        try:
            body = await client.get(base, params={"page": page, "size": 10})
            if "page" in body and (
                type(body["page"]["number"]) is not int or body["page"]["number"] != page
            ):
                raise ValueError
            matches = [r for r in bounded(body["content"], 10) if r["id"] == record_id]
            if len(matches) != 1:
                return reject("not_found")
            row = await client.get(
                f"/{group}/{record_id}" if group != "contacts" else base + "/" + record_id
            )
            if row["id"] != record_id:
                raise ValueError
            if group != "contacts":
                if (
                    not ID.fullmatch(row["companyId"])
                    or matches[0]["companyId"] != row["companyId"]
                ):
                    raise ValueError
            return json.dumps({"verified": True})
        except Exception:
            return reject("upstream_error")

    @tool("orders")
    async def pax8_verify_order(order_id: str, page: Page = 0) -> str:
        """Verify an order ID and company against a visible ten-item orders page."""
        return await check("orders", order_id, page)

    @tool("contacts")
    async def pax8_verify_company_contact(company_id: str, contact_id: str, page: Page = 0) -> str:
        """Verify a contact against one ten-item company contacts page."""
        return await check("contacts", contact_id, page, company_id)

    @tool("invoices")
    async def pax8_verify_invoice(invoice_id: str, page: Page = 0) -> str:
        """Verify an invoice ID and company against a visible ten-item invoices page."""
        return await check("invoices", invoice_id, page)

    @tool("usage")
    async def pax8_verify_usage_summary(
        subscription_id: str, usage_summary_id: str, page: Page = 0
    ) -> str:
        """Verify a summary against one ten-item subscription usage page."""
        return await check("usage-summaries", usage_summary_id, page, subscription_id)

    async def count(record_id, history):
        name = "pax8_count_subscription_history" if history else "pax8_count_product_dependencies"
        if check_grant is None or check_grant(name) is not True:
            return reject("unauthorized")
        if not ID.fullmatch(record_id):
            return reject("invalid_argument")
        client = client_factory()
        if client is None:
            return reject("not_configured")
        try:
            if history:
                payload = await client.get(f"/subscriptions/{record_id}/history")
                return json.dumps({"returned": len(bounded(payload["content"]))})
            payload = await client.get(f"/products/{record_id}/dependencies")
            return json.dumps(
                {
                    k: len(bounded(payload[k]))
                    for k in ("productDependencies", "commitmentDependencies")
                }
            )
        except Exception:
            return reject("upstream_error")

    @tool("products", True)
    async def pax8_count_product_dependencies(product_id: str) -> str:
        """Count the product and commitment dependencies of one product."""
        return await count(product_id, False)

    @tool("subscriptions", True)
    async def pax8_count_subscription_history(subscription_id: str) -> str:
        """Count records in a single subscription history response."""
        return await count(subscription_id, True)
