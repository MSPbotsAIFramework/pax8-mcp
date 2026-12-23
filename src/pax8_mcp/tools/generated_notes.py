"""Per-tool wording for the generated tools: what a change does and whether it can be undone."""
from .generated_ops import OPS

NEVER_SERVED = frozenset()
# Returns a bearer token in plain text; only this tool's answer carries it (never logged, never in errors).
SECRET_TOOLS = {"pax8_create_access_token": "[sensitive data: returns a bearer access token in plain text; the token appears only in this tool's answer]"}


def describe(op):
    if op["name"] == "pax8_create_access_token":
        return ("A new Pax8 bearer access token (valid 24 hours) for the client id and "
                "secret given in the body. The client secret you send is not stored or logged by this server.")
    return op["summary"]


_DELETE = "Deletes it in Pax8; Pax8 documents no way to restore it, so treat it as permanent."
_BY_NAME = {
    "pax8_create_access_token": "Issues a new token; tokens already issued stay valid until they expire. Nothing in Pax8 data changes.",
    "pax8_create_company": "Creates a new company in the partner account. It cannot be removed through this API.",
    "pax8_update_company": "Overwrites the given company fields. The previous values are not kept.",
    "pax8_create_order": "Places a real order that starts billing and provisioning. Pax8 has no undo; a subscription must be cancelled afterwards.",
    "pax8_update_subscription_c5a6c5": "Changes the subscription (for example quantity or term), which changes billing. Not reversible by this API except by another change.",
    "pax8_cancel_subscription": "Cancels the subscription; billing and licenses end, possibly with commitment charges. It cannot be undone.",
    "pax8_update_contact": "Overwrites the contact record with the given values; previous values are not kept.",
    "pax8_create_contact": "Creates a contact on the company. Delete it with pax8_delete_contact.",
    "pax8_webhooks_create": "Creates a webhook that sends partner events to the given URL. Delete it with pax8_webhooks_delete. The shared secret is not shown.",
    "pax8_webhooks_delete": "Deletes the webhook and stops event delivery. It has to be created again to restore it.",
    "pax8_update_status": "Turns a webhook on or off, which starts or stops event delivery.",
    "pax8_update_configuration": "Changes the webhook delivery configuration; the old values are not kept.",
    "pax8_replace_webhook_topics": "Replaces the whole topic list of the webhook; topics left out are removed.",
    "pax8_test_webhook_topic": "Sends a test event to the webhook's endpoint (an external call to the receiver).",
    "pax8_retry_webhook_delivery": "Sends a logged webhook delivery again to the receiver; it may be processed twice there.",
    "pax8_save_usage_lines": "Records usage lines that change what is billed. Pax8 has no undo through this API.",
    "pax8_save_usage_lines_with_aggregate": "Records aggregated usage lines that change what is billed. Pax8 has no undo through this API.",
    "pax8_create_order_event": "Creates a simulated provisioning order event in the test (simulation) flow.",
    "pax8_create_provision_result": "Reports a provisioning result to Pax8 for the request; it can change the order state.",
    "pax8_create_attempt_for_request": "Records a provisioning attempt for the request; it can change the order state.",
    "pax8_update_quote": "Overwrites the quote with the given content; previous content is not kept.",
    "pax8_take_quote_ownership": "Makes the caller the owner of the quote; the previous owner loses ownership.",
    "pax8_bulk_delete_line_items": "Deletes all the listed line items of the quote; Pax8 documents no way to restore them.",
    "pax8_add_quote_access_list_entry": "Shares the quote with another user or company, who can then read it.",
    "pax8_replace_library_attachment": "Replaces the file of a library attachment; the old file is not kept.",
}
_POST = "Adds new data in Pax8; it does not overwrite existing data."
_PUT = "Overwrites existing data with the given values; the previous values are not kept."

EFFECTS = {}
for _op in OPS:
    if _op["cls"] not in ("write", "high_risk"):
        continue
    _m = _op["method"]
    EFFECTS[_op["name"]] = _BY_NAME.get(_op["name"]) or (_DELETE if _m == "DELETE" else _PUT if _m in ("PUT", "PATCH") else _POST)

# Adding and starting calls are not overwrites even though they are POST with side effects; bulk-delete is a POST that deletes.
ADDITIVE = frozenset(n for n, o in ((o["name"], o) for o in OPS) if o["method"] == "POST" and o["cls"] in ("write", "high_risk")
                     and "delete" not in n and n not in ("pax8_update_configuration", "pax8_update_status",
                                                         "pax8_update_webhook_topic_configuration"))
NOT_IDEMPOTENT = frozenset({"pax8_create_order", "pax8_save_usage_lines", "pax8_save_usage_lines_with_aggregate",
                            "pax8_retry_webhook_delivery", "pax8_test_webhook_topic"})
OVERWRITES = frozenset({"pax8_update_configuration", "pax8_update_status", "pax8_update_webhook_topic_configuration",
                        "pax8_bulk_delete_line_items"})
