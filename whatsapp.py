"""WhatsApp Business Platform (Meta Cloud API) helper.

    send_template(to, template, params, lang="en", button_param=None, order_id=None)

* Never raises: returns {"ok": bool, "wamid": str|None, "error": str|None}, so a
  WhatsApp outage can never break checkout.
* Logs every attempt to the whatsapp_messages table; the /webhook/whatsapp
  endpoint later updates the row's status (sent / delivered / read / failed).
* With WA_DRY_RUN (default when WA_TOKEN is not set) the payload is only logged.
"""
import hashlib
import hmac
import json
import logging
import re

import requests

import config
from db import get_db

log = logging.getLogger("sadhana.whatsapp")

# Meta error 132001 = "template name does not exist in the translation"
TEMPLATE_MISSING_FOR_LANG = 132001


def clean_param(value, max_len=900):
    """Template variables may not contain newlines/tabs or >4 consecutive spaces
    (Meta error 132018). Collapse them and keep the text short."""
    text = re.sub(r"\s+", " ", str(value)).strip()
    if len(text) > max_len:
        text = text[: max_len - 1] + "…"
    return text or "-"


def build_template_payload(to, template, params, lang, button_param=None):
    components = [{
        "type": "body",
        "parameters": [{"type": "text", "text": clean_param(p)} for p in params],
    }]
    if button_param is not None:
        # The approved template has a URL button like https://site.com/pay/{{1}};
        # we fill in the {{1}} suffix.
        components.append({
            "type": "button",
            "sub_type": "url",
            "index": "0",
            "parameters": [{"type": "text", "text": str(button_param)}],
        })
    return {
        "messaging_product": "whatsapp",
        "recipient_type": "individual",
        "to": to.lstrip("+"),
        "type": "template",
        "template": {"name": template, "language": {"code": lang}, "components": components},
    }


def _post(payload):
    url = f"{config.WA_GRAPH_URL}/{config.WA_API_VERSION}/{config.WA_PHONE_ID}/messages"
    headers = {"Authorization": f"Bearer {config.WA_TOKEN}", "Content-Type": "application/json"}
    last_exc = None
    for _attempt in range(2):  # one retry for network errors / 5xx
        try:
            resp = requests.post(url, headers=headers, json=payload, timeout=10)
        except requests.RequestException as exc:
            last_exc = exc
            continue
        if resp.status_code >= 500:
            last_exc = RuntimeError(f"HTTP {resp.status_code}: {resp.text[:300]}")
            continue
        return resp
    raise last_exc


def _log_message(order_id, to, template, lang, status, wamid=None, error=None):
    """Separate connection so a logging failure never touches the order transaction."""
    try:
        conn = get_db()
        cur = conn.cursor()
        cur.execute(
            "INSERT INTO whatsapp_messages (order_id, to_number, template, lang, wamid, status, error) "
            "VALUES (%s, %s, %s, %s, %s, %s, %s)",
            (order_id, to, template, lang, wamid, status, (error or "")[:2000] or None),
        )
        conn.commit()
        cur.close()
        conn.close()
    except Exception:  # noqa: BLE001
        log.exception("could not write whatsapp_messages row")


def pick_lang(lang):
    """Use the customer's language if we have an approved translation, else default."""
    if lang:
        lang = lang.replace("-", "_")
        for candidate in (lang, lang.split("_")[0]):
            if candidate in config.WA_TEMPLATE_LANGS:
                return candidate
    return config.WA_DEFAULT_LANG


def send_template(to, template, params, lang=None, button_param=None, order_id=None):
    lang = pick_lang(lang)
    if not to:
        err = "no recipient number (set OWNER_NUMBER in .env)"
        log.warning("WhatsApp %s not sent: %s", template, err)
        _log_message(order_id, "", template, lang, "error", error=err)
        return {"ok": False, "wamid": None, "error": err}

    payload = build_template_payload(to, template, params, lang, button_param)

    if config.WA_DRY_RUN:
        log.info("[WA DRY RUN] %s", json.dumps(payload, ensure_ascii=False))
        _log_message(order_id, to, template, lang, "dry_run")
        return {"ok": True, "wamid": None, "error": None, "dry_run": True}

    try:
        resp = _post(payload)
        data = resp.json() if resp.content else {}
    except Exception as exc:  # noqa: BLE001 - network failure, bad JSON, ...
        err = f"{type(exc).__name__}: {exc}"
        log.error("WhatsApp send failed (%s to %s): %s", template, to, err)
        _log_message(order_id, to, template, lang, "error", error=err)
        return {"ok": False, "wamid": None, "error": err}

    if resp.ok and data.get("messages"):
        wamid = data["messages"][0].get("id")
        _log_message(order_id, to, template, lang, "accepted", wamid=wamid)
        return {"ok": True, "wamid": wamid, "error": None}

    error = data.get("error", {}) if isinstance(data, dict) else {}
    if error.get("code") == TEMPLATE_MISSING_FOR_LANG and lang != config.WA_DEFAULT_LANG:
        log.warning("template %s not approved in %s; retrying in %s", template, lang, config.WA_DEFAULT_LANG)
        return send_template(to, template, params, config.WA_DEFAULT_LANG, button_param, order_id)

    err = f"HTTP {resp.status_code} code={error.get('code')} {error.get('message') or resp.text[:500]}"
    details = (error.get("error_data") or {}).get("details")
    if details:
        err += f" ({details})"
    log.error("WhatsApp API error (%s to %s): %s", template, to, err)
    _log_message(order_id, to, template, lang, "error", error=err)
    return {"ok": False, "wamid": None, "error": err}


def verify_signature(raw_body, header_value):
    """Check Meta's X-Hub-Signature-256 header (HMAC-SHA256 of the raw body with the app secret)."""
    if not config.WA_APP_SECRET:
        log.warning("WA_APP_SECRET not set: accepting unsigned webhook (development only!)")
        return True
    if not header_value or not header_value.startswith("sha256="):
        return False
    expected = hmac.new(config.WA_APP_SECRET.encode(), raw_body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, header_value[len("sha256="):])
