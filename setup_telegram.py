"""
Telegram setup helper.

Usage:
  1. Send any message to your bot from the Telegram app (so it knows your chat).
  2. Run: py setup_telegram.py
  3. The script will fetch updates and print/save your chat ID.
"""
import os
import sys

import requests
from dotenv import load_dotenv

load_dotenv()

TOKEN = os.getenv("TELEGRAM_BOT_TOKEN", "")


def main():
    if not TOKEN:
        print("ERROR: No TELEGRAM_BOT_TOKEN found in .env file.")
        sys.exit(1)

    print(f"Using bot token: {TOKEN[:15]}...{TOKEN[-5:]}")
    print()
    print("STEP 1: Open Telegram and send ANY message to your bot.")
    print("        Find your bot by username (from @BotFather).")
    print()
    input("Press Enter once you've sent a message to the bot... ")

    print("\nFetching updates from Telegram...")
    try:
        resp = requests.get(f"https://api.telegram.org/bot{TOKEN}/getUpdates", timeout=15)
        resp.raise_for_status()
        data = resp.json()
    except Exception as e:
        print(f"ERROR talking to Telegram: {e}")
        sys.exit(1)

    if not data.get('ok'):
        print(f"ERROR: Telegram returned: {data}")
        sys.exit(1)

    updates = data.get('result', [])
    if not updates:
        print("No messages found. Make sure you sent a message to your bot.")
        print("Try again in a few seconds.")
        sys.exit(1)

    # Extract unique chat IDs
    chats = {}
    for u in updates:
        msg = u.get('message') or u.get('edited_message')
        if msg and 'chat' in msg:
            chat = msg['chat']
            chats[chat['id']] = chat

    if not chats:
        print("No chats found in updates.")
        sys.exit(1)

    print(f"\nFound {len(chats)} chat(s):")
    for cid, info in chats.items():
        name = info.get('first_name', info.get('title', '?'))
        print(f"  Chat ID: {cid}  Name: {name}  Type: {info.get('type')}")

    # If there's exactly one chat, save it
    if len(chats) == 1:
        chat_id = list(chats.keys())[0]
        update_env(str(chat_id))
        send_test_message(chat_id)
    else:
        print("\nMultiple chats found. Pick one:")
        ids = list(chats.keys())
        for i, cid in enumerate(ids):
            print(f"  [{i}] {cid}")
        try:
            idx = int(input("Enter index: "))
            chat_id = ids[idx]
            update_env(str(chat_id))
            send_test_message(chat_id)
        except (ValueError, IndexError):
            print("Invalid selection.")
            sys.exit(1)


def update_env(chat_id: str):
    """Update .env with the discovered chat ID."""
    env_file = ".env"
    lines = []
    if os.path.exists(env_file):
        with open(env_file, 'r') as f:
            lines = f.readlines()

    # Update or add TELEGRAM_CHAT_ID line
    new_lines = []
    found = False
    for line in lines:
        if line.startswith("TELEGRAM_CHAT_ID"):
            new_lines.append(f"TELEGRAM_CHAT_ID={chat_id}\n")
            found = True
        else:
            new_lines.append(line)
    if not found:
        new_lines.append(f"TELEGRAM_CHAT_ID={chat_id}\n")

    with open(env_file, 'w') as f:
        f.writelines(new_lines)
    print(f"\n.env updated with TELEGRAM_CHAT_ID={chat_id}")


def send_test_message(chat_id):
    """Send a test message to verify everything works."""
    print(f"\nSending test message to chat {chat_id}...")
    try:
        resp = requests.post(
            f"https://api.telegram.org/bot{TOKEN}/sendMessage",
            json={
                'chat_id': chat_id,
                'text': '✅ *Crypto Signal Tracker connected!*\n\n'
                        'You will now receive STRONG BUY alerts here.',
                'parse_mode': 'Markdown',
            },
            timeout=10,
        )
        if resp.ok:
            print("Test message sent! Check your Telegram.")
        else:
            print(f"Test failed: {resp.text}")
    except Exception as e:
        print(f"Error: {e}")


if __name__ == '__main__':
    main()
