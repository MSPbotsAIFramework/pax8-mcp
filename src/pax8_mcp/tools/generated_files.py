"""File upload and download operations the spec generator leaves out (multipart bodies, zip stream).

A file part is given as {"filename": ..., "content_base64": ..., "content_type": ...}; the client builds the multipart body.
"""


def _p(py, wire, desc="", loc="path", req=True, typ="string"):
    return {"py": py, "wire": wire, "loc": loc, "req": req, "type": typ, "item": None, "enum": None, "csv": False, "desc": desc}


_FILE = "{filename, content_base64, content_type}"

FILE_OPS = [
    {"name": "pax8_download_quote_attachments_zip", "oid": "downloadAllAttachmentsAsZip", "method": "GET",
     "path": "/v2/quotes/{quoteId}/attachments", "cls": "restricted_read",
     "summary": "Download all quote attachments. Returns the zip as content_base64 when it is small; otherwise only its size.",
     "params": [_p("quote_id", "quoteId"), _p("download_zip", "downloadZip", "Send true to get the zip", "query", False, "boolean")],
     "body": None},
    {"name": "pax8_upload_attachment_to_quote", "oid": "uploadAttachmentToQuote", "method": "POST",
     "path": "/v2/quotes/{quoteId}/attachments", "cls": "write",
     "summary": "Upload attachments to quote. Body: {\"attachments\": [" + _FILE + ", ...]}.",
     "params": [_p("quote_id", "quoteId")],
     "body": {"kind": "multipart", "ct": "multipart/form-data", "req": True,
              "desc": "Files to upload: {\"attachments\": [" + _FILE + "]}"}},
    {"name": "pax8_upload_attachment_to_library", "oid": "uploadAttachmentToLibrary", "method": "POST",
     "path": "/v2/quote-attachments", "cls": "write",
     "summary": "Upload attachments to library. Body: {\"attachments\": [" + _FILE + ", ...]}.",
     "params": [],
     "body": {"kind": "multipart", "ct": "multipart/form-data", "req": True,
              "desc": "Files to upload: {\"attachments\": [" + _FILE + "]}"}},
    {"name": "pax8_replace_library_attachment", "oid": "replaceLibraryAttachment", "method": "PATCH",
     "path": "/v2/quote-attachments/{attachmentId}", "cls": "write",
     "summary": "Replace library attachment. Body: {\"attachment\": " + _FILE + "}.",
     "params": [_p("attachment_id", "attachmentId")],
     "body": {"kind": "multipart", "ct": "multipart/form-data", "req": True,
              "desc": "New file: {\"attachment\": " + _FILE + "}"}},
]

# POST /v1/token: the one operation that hands out a bearer token. Its answer is the only place the token appears.
TOKEN_OPS = [
    {"name": "pax8_create_access_token", "oid": "createAccessToken", "method": "POST", "path": "/v1/token", "cls": "high_risk",
     "summary": "Create a new access token. Body: {\"client_id\", \"client_secret\", \"audience\" (https://api.pax8.com, api://p8p.client, "
                "api://provisioning or api://usage), \"grant_type\": \"client_credentials\"}.",
     "params": [],
     "body": {"kind": "json", "ct": "application/json", "req": True,
              "desc": "{client_id, client_secret, audience, grant_type='client_credentials'}"}},
]
