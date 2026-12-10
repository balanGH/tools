# 💬 Local Chat

Private one-to-one chat between devices on the same Wi-Fi or LAN. No internet and no account needed.

## Run

```bash
pip install "websockets>=13"
python server.py            # or: python server.py --port 9000
```

The server prints its address, such as `http://192.168.1.20:8080`. Open it in a browser on each device (phone, laptop and so on), pick a username and log in. The same port serves the page and the chat connection.

You can also open `client.html` directly as a file. It then shows a **Server address** box for you to fill in.

## Features

- An online users list: click a name to chat with them.
- Message status ticks: ✓ sent, ✓✓ delivered, blue ✓✓ seen, ✗ when the user isn't online.
- A typing indicator.
- Image sending, up to 3 MB.
- Enter sends, Shift+Enter adds a new line.
- Chat history is saved in each browser, separately for each username. **Clear** deletes it.

## Notes

- Messages go through the server unencrypted and aren't stored there. Use it on networks you trust.
- Each username can only be logged in once at a time.
- `--host 127.0.0.1` limits the server to this PC, for testing.
