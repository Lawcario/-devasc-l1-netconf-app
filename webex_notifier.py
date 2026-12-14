import os
from datetime import datetime, timezone
from typing import Tuple
import requests
from dotenv import load_dotenv

load_dotenv()

WEBEX_MESSAGES_URL = "https://webexapis.com/v1/messages"


def send_change_notification(
    engineer_name: str,
    device_host: str,
    before_state: dict,
    after_state: dict,
    verification_results: list,
) -> Tuple[bool, str]:
    """Post a formatted Markdown change summary to the WebEx SE Team room."""
    token = os.getenv("WEBEX_BOT_TOKEN")
    room_id = os.getenv("WEBEX_ROOM_ID")

    if not token or not room_id:
        return False, "Missing WEBEX_BOT_TOKEN or WEBEX_ROOM_ID in .env"

    timestamp = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")
    all_passed = all(item["passed"] for item in verification_results)
    status_badge = "✅ ALL CHECKS VERIFIED" if all_passed else "⚠️ VERIFICATION WARNING"

    lines = [
        f"### 🛠️ Network Configuration Change Report ({status_badge})",
        f"* **L1 Support Engineer:** `{engineer_name}`",
        f"* **Target Device:** `{device_host}` (`{before_state['hostname']}` → `{after_state['hostname']}`)",
        f"* **Timestamp:** `{timestamp}`",
        "",
        "**Applied & Verified YANG Changes:**",
    ]

    for item in verification_results:
        icon = "✅" if item["passed"] else "❌"
        lines.append(
            f"* {icon} **{item['item']}:** `{item['actual']}` *(Expected: `{item['expected']}`)*"
        )

    markdown_body = "\n".join(lines)

    headers = {
        "Authorization": f"Bearer {token}",
        "Content-Type": "application/json",
    }
    payload = {
        "roomId": room_id,
        "markdown": markdown_body,
    }

    try:
        response = requests.post(
            WEBEX_MESSAGES_URL, headers=headers, json=payload, timeout=15
        )
        response.raise_for_status()
        return True, f"Notification sent to WebEx (Message ID: {response.json().get('id')})"
    except requests.RequestException as exc:
        return False, f"WebEx API error: {exc}"


if __name__ == "__main__":
    ok, msg = send_change_notification(
        engineer_name="L1-SmokeTest",
        device_host=os.getenv("CSR_HOST", "192.168.56.101"),
        before_state={"hostname": "CSR1kv"},
        after_state={"hostname": "CSR1kv"},
        verification_results=[
            {
                "item": "WebEx Bot Connectivity Test",
                "expected": "Connected",
                "actual": "Connected",
                "passed": True,
            }
        ],
    )
    print(msg)
