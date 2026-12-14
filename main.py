import warnings

warnings.filterwarnings("ignore", message=".*Python 3.8.*")
try:
    from cryptography.utils import CryptographyDeprecationWarning

    warnings.filterwarnings("ignore", category=CryptographyDeprecationWarning)
except ImportError:
    pass

import ipaddress
import os
import re
import sys
from dotenv import load_dotenv
from netconf_manager import (
    apply_three_changes,
    get_running_state,
    verify_three_changes,
)
from webex_notifier import send_change_notification

load_dotenv()

HOSTNAME_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9-]{0,61}[A-Za-z0-9]?$")


def prompt_with_default(prompt_text: str, default_val: str = "") -> str:
    """Prompt user and return default if Enter is pressed on a non-empty default."""
    suffix = f" [{default_val}]" if default_val else ""
    value = input(f"{prompt_text}{suffix}: ").strip()
    return value if value else default_val


def get_valid_engineer_name() -> str:
    while True:
        name = input("Enter L1 Engineer Name / ID (e.g., J. Dela Cruz - L1): ").strip()
        if len(name) >= 2:
            return name
        print("  [Guardrail] Engineer Name/ID is required for audit logging.")


def get_valid_interface(available_interfaces: list) -> str:
    print(f"  Available interfaces on router: {', '.join(available_interfaces)}")
    default_if = available_interfaces[0] if available_interfaces else "GigabitEthernet1"
    while True:
        iface = prompt_with_default("1. Target Interface for Description Update", default_if)
        if iface in available_interfaces:
            return iface
        print(f"  [Guardrail] Interface '{iface}' does not exist on this router. Choose from the list above.")


def get_valid_description(prompt_label: str, default_desc: str) -> str:
    while True:
        desc = prompt_with_default(prompt_label, default_desc)
        if 1 <= len(desc) <= 200:
            return desc
        print("  [Guardrail] Description must be between 1 and 200 characters.")


def get_valid_loopback_num() -> int:
    while True:
        raw = prompt_with_default("2a. Loopback Interface Number (1-999)", "100")
        if raw.isdigit() and 1 <= int(raw) <= 999:
            return int(raw)
        print("  [Guardrail] Loopback number must be an integer between 1 and 999.")


def get_valid_ipv4(prompt_label: str, default_ip: str) -> str:
    while True:
        raw_ip = prompt_with_default(prompt_label, default_ip)
        try:
            ipaddress.IPv4Address(raw_ip)
            return raw_ip
        except ValueError:
            print(f"  [Guardrail] '{raw_ip}' is not a valid IPv4 address.")


def get_valid_netmask(default_mask: str = "255.255.255.0") -> str:
    while True:
        raw_mask = prompt_with_default("2c. Loopback Subnet Mask", default_mask)
        try:
            if raw_mask.count(".") == 3:
                ipaddress.IPv4Network(f"0.0.0.0/{raw_mask}", strict=True)
                return raw_mask
        except ValueError:
            pass
        print(f"  [Guardrail] '{raw_mask}' is not a valid dotted-decimal subnet mask.")


def get_valid_hostname(current_hostname: str) -> str:
    suggested = f"{current_hostname}-L1" if not current_hostname.endswith("-L1") else current_hostname
    while True:
        hostname = prompt_with_default("3. New Device Hostname", suggested)
        if HOSTNAME_PATTERN.match(hostname):
            return hostname
        print("  [Guardrail] Hostname must be 1-63 alphanumeric characters or hyphens (no spaces).")


def print_state_summary(title: str, state: dict) -> None:
    print(f"\n--- {title} ---")
    print(f"Hostname: {state['hostname']}")
    for name, info in state["interfaces"].items():
        ip_str = f"{info['ip']}/{info['netmask']}" if info["ip"] else "unassigned"
        desc_str = info["description"] if info["description"] else "(none)"
        print(f"  * {name}: IP={ip_str} | Description='{desc_str}'")


def main() -> None:
    device_host = os.getenv("CSR_HOST", "192.168.56.101")
    print("============================================================")
    print("   DEVASC L1 Support Engineer — Guardrailed NETCONF CLI")
    print("============================================================")

    engineer_name = get_valid_engineer_name()

    print(f"\nConnecting to CSR1000v ({device_host}:830) via NETCONF...")
    try:
        before_state = get_running_state()
    except Exception as exc:
        print(f"[ERROR] Unable to retrieve running-config from {device_host}: {exc}")
        sys.exit(1)

    print_state_summary("CURRENT ROUTER STATE (BEFORE)", before_state)

    print("\n--- ENTER GUARDRAILED CONFIGURATION PARAMETERS ---")
    available_ifaces = list(before_state["interfaces"].keys())
    target_iface = get_valid_interface(available_ifaces)
    new_desc = get_valid_description(
        f"1b. New Description for {target_iface}",
        f"Managed by L1 Support ({engineer_name})",
    )

    lb_num = get_valid_loopback_num()
    lb_ip = get_valid_ipv4(f"2b. Loopback{lb_num} IPv4 Address", "10.100.100.1")
    lb_mask = get_valid_netmask("255.255.255.0")
    lb_desc = get_valid_description(
        f"2d. Loopback{lb_num} Description",
        f"L1 Loopback provisioned by {engineer_name}",
    )

    new_hostname = get_valid_hostname(before_state["hostname"])

    print("\n--- REVIEW PLANNED YANG/NETCONF CHANGES ---")
    print(f"  1. Interface Description : {target_iface} -> '{new_desc}'")
    print(f"  2. Loopback Interface    : Loopback{lb_num} -> {lb_ip} {lb_mask} ('{lb_desc}')")
    print(f"  3. Router Hostname       : {before_state['hostname']} -> {new_hostname}")

    confirm = input("\nApply these 3 changes to running-config? [y/N]: ").strip().lower()
    if confirm not in ("y", "yes"):
        print("Operation cancelled by user. No changes were pushed.")
        sys.exit(0)

    print("\nPushing YANG XML payloads via NETCONF <edit-config>...")
    try:
        rpc_results = apply_three_changes(
            target_interface=target_iface,
            new_description=new_desc,
            loopback_num=lb_num,
            loopback_desc=lb_desc,
            loopback_ip=lb_ip,
            loopback_mask=lb_mask,
            new_hostname=new_hostname,
        )
        for res in rpc_results:
            print(f"  [{'OK' if res['ok'] else 'FAIL'}] {res['change']}")
    except Exception as exc:
        print(f"[ERROR] NETCONF edit-config failed: {exc}")
        sys.exit(1)

    print("\nRe-reading running-config to verify all 3 changes...")
    after_state = get_running_state()
    print_state_summary("UPDATED ROUTER STATE (AFTER)", after_state)

    verification = verify_three_changes(
        after_state=after_state,
        target_interface=target_iface,
        expected_description=new_desc,
        loopback_num=lb_num,
        expected_ip=lb_ip,
        expected_hostname=new_hostname,
    )

    print("\n--- AUTOMATED VERIFICATION SUMMARY ---")
    for check in verification:
        status = "PASS" if check["passed"] else "FAIL"
        print(f"  [{status}] {check['item']}: '{check['actual']}'")

    print("\nSending change notification to WebEx SE Team space...")
    sent, webex_msg = send_change_notification(
        engineer_name=engineer_name,
        device_host=device_host,
        before_state=before_state,
        after_state=after_state,
        verification_results=verification,
    )
    print(f"  {webex_msg}")


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("\nOperation cancelled by user.")
        sys.exit(0)
