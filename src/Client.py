
import threading
import time
from TransportProtocolApi import TransportLayer
from ApplicationProtocol import ApplicationProtocol, AppMessage, MessageType


class Client:
    def __init__(self, server_host='127.0.0.1', port=9000, https_port=8443):
        print("\n---- Secure Messaging Client ----")
        self.nickname = input("Enter your nickname: ").strip()
        if not self.nickname:
            self.nickname = f"User{time.time_ns() % 1000}"

        self.mode = self._get_mode_selection()
        self.running = True

        # Initialize transport layer
        self.transport = TransportLayer(
            mode='client',
            operation_mode=self.mode,
            host=server_host,
            port=port,
            https_port=https_port
        )

        # Initialize application protocol
        self.app_proto = ApplicationProtocol(self.transport, self.mode)

        # Set server address based on mode
        if self.mode in ['default', 'secure']:
            # UDP mode: use (host, port)
            self.server_addr = (server_host, port)
        else:
            # HTTPS mode: use server URL
            self.server_addr = server_host

        print(f"<> Client initialized in {self.mode.upper()} mode")

    def _get_mode_selection(self):

        print("\n---- Select Connection Mode ----")
        print("1. DEFAULT   ")
        print("2. SECURE       ")
        print("3. OBFS        ")
        print("4. SECURE_OBFS  ")

        choice = input("Select mode [1-4]: ").strip()
        modes = {"1": "default", "2": "secure", "3": "obfs", "4": "secure_obfs"}
        selected = modes.get(choice, "default")
        print(f"<> Selected mode: {selected.upper()}\n")
        return selected

    def perform_handshake(self):
        #Perform initial handshake with server
        print(f"<*> Connecting to server as '{self.nickname}'...")

        # Create HELLO message with nickname
        hello_msg = AppMessage(
            MessageType.HELLO,
            {"nickname": self.nickname}
        )

        # Send HELLO
        if not self.app_proto.send_message(hello_msg, self.server_addr):
            print("[!] Failed to send HELLO message")
            return False

        print("<*> HELLO sent, waiting for response...")

        # Wait for HELLO response (with timeout)
        max_attempts = 5
        for attempt in range(max_attempts):
            resp, _ = self.app_proto.receive_message()

            if resp and resp.type == MessageType.HELLO:
                welcome_text = resp.payload.get('text', 'Connected')
                print(f"<+> Server: {welcome_text}")
                return True

            time.sleep(0.5)

        print("<!> Handshake timeout - no response from server")
        return False

    def receive_loop(self):
        #background thread to receive messages
        print("<*> Messaging started")

        while self.running:
            try:
                msg, addr = self.app_proto.receive_message()

                if msg:
                    if msg.type == MessageType.MSG:
                        # Chat message
                        text = msg.payload.get('text', '')
                        print(f"\n{text}\n>> ", end="", flush=True)

                    elif msg.type == MessageType.HELLO:

                        text = msg.payload.get('text', '')
                        print(f"\n[Server]: {text}\n>> ", end="", flush=True)

                time.sleep(0.1)

            except Exception as e:
                if self.running:
                    print(f"\n[ERROR] Receive: {e}\n>> ", end="", flush=True)
                time.sleep(0.5)

    def start(self):
        #to start client
        # Perform handshake
        if not self.perform_handshake():
            print("[!] Connection failed. Exiting.")
            return

        print("\n--- Connected! ----")
        print("Type your message and press Enter to send.")
        print("Type 'exit' or press Ctrl+C to quit.\n")

        # Start receive thread
        recv_thread = threading.Thread(target=self.receive_loop, daemon=True)
        recv_thread.start()

        # Main input loop
        try:
            while self.running:
                try:
                    text = input(">> ")

                    if text.lower() == 'exit':
                        print("<*> Disconnecting...")
                        self.running = False
                        break

                    if text.strip():
                        # Send chat message
                        success = self.app_proto.send_chat_message(text, self.server_addr)
                        if not success:
                            print("[!] Failed to send message")

                except EOFError:

                    self.running = False
                    break

        except KeyboardInterrupt:
            print("\n<*> Interrupted by user")
            self.running = False

        finally:
            # Send FIN message
            try:
                self.app_proto.send_fin(self.server_addr)
            except:
                pass


            try:
                self.transport.close()
            except:
                pass

            print("<*> Disconnected.")


if __name__ == "__main__":
    client = Client(
        server_host='127.0.0.1',
        port=9000,
        https_port=8443
    )
    client.start()