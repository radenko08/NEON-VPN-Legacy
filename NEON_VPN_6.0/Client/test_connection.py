"""Optional terminal demo, using exactly the same TCP client as the GUI."""
from getpass import getpass
from proxy_engine import NetworkClient, ProxyManager


def main():
    network = NetworkClient()
    proxy = ProxyManager(network)
    username = input("Username: ").strip()
    password = getpass("Password: ")
    try:
        code, message = network.authenticate("login", username, password)
        print(code, message)
        if code != 200:
            return
        size, seconds = proxy.connect()
        print(f"Verified NEON TCP data: {size} bytes, SHA-256 OK, {seconds:.2f}s")
        print(f"Local SOCKS5: 127.0.0.1:{proxy.port}")
        status, received = proxy.web_test()
        print(f"Web request through proxy: HTTP {status}, read {received} response bytes")
        print("Forwarded browser/HTTP bytes (upload, download):", proxy.stats())
        input("Press Enter to stop proxy and log out...")
    finally:
        proxy.end_session()


if __name__ == "__main__":
    main()
