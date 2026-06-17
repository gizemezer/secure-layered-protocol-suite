
import threading
import time
from TransportProtocolApi import TransportLayer, tp_recv
from ApplicationProtocol import ApplicationProtocol, AppMessage, MessageType


class Server:

    def __init__(self, host='127.0.0.1', port=9000, https_port=8443):
        self.clients = {}  # {addr: nickname}
        self.clients_lock = threading.Lock()
        self.running = True
        self.mode = self._get_mode_selection()

        # Transport layer
        self.transport = TransportLayer(
            mode='server',
            operation_mode=self.mode,
            host=host,
            port=port,
            https_port=https_port
        )
        self.app_proto = ApplicationProtocol(self.transport, self.mode)

        print(f"Server started in {self.mode.upper()} mode")
        print(f"Listening on port {https_port if self.mode in ['obfs', 'secure_obfs'] else port}")

    def _get_mode_selection(self):
        print("\n-----Server Mode Selection-----")
        print("1. DEFAULT  ")
        print("2. SECURE   ")
        print("3. OBFS     ")
        print("4. SECURE_OBFS  ")
        choice = input("Select mode [1-4]: ").strip()
        modes = {"1": "default", "2": "secure", "3": "obfs", "4": "secure_obfs"}
        selected = modes.get(choice, "default")
        print(f"->Selected mode: {selected.upper()}\n")
        return selected

    def get_client_key(self, addr):

        if isinstance(addr, tuple):
            return addr  # UDP mode
        else:
            return addr  # HTTPS mode

    def process_packet(self, data, addr):
        """packet in separate thread"""
        try:
            client_key = self.get_client_key(addr)

            # Decrypt/decode application layer
            raw_data = self.app_proto.security.process_incoming(data)
            app_msg = AppMessage.from_bytes(raw_data)

            #HELLO so Handshake
            if app_msg.type == MessageType.HELLO:
                nick = app_msg.payload.get('nickname', 'Guest')


                with self.clients_lock:
                    self.clients[client_key] = nick

                print(f"<>>New client: {nick} (ID: {str(client_key)[:16]}...)")

                # Send response
                resp = AppMessage(
                    MessageType.HELLO,
                    {"text": f"Welcome {nick}! Server ready."}
                )
                self.app_proto.send_message(resp, addr)

            # MSG
            elif app_msg.type == MessageType.MSG:
                text = app_msg.payload.get('text', '')

                # Get sender nickname
                with self.clients_lock:
                    sender_nick = self.clients.get(client_key, "Unknown")
                    client_list = list(self.clients.items())

                print(f"[MSG] {sender_nick}: {text}")

                # Broadcast to all OTHER clients
                relay_msg = AppMessage(
                    MessageType.MSG,
                    {"text": f"[{sender_nick}]: {text}"}
                )

                broadcast_threads = []
                for target_key, target_nick in client_list:
                    if target_key != client_key:
                        t = threading.Thread(
                            target=self.safe_send,
                            args=(relay_msg, target_key),
                            daemon=True
                        )
                        t.start()
                        broadcast_threads.append(t)


                for t in broadcast_threads:
                    t.join(timeout=1.0)

            #FIN Disconnect
            elif app_msg.type == MessageType.FIN:
                with self.clients_lock:
                    nick = self.clients.pop(client_key, "Unknown")
                print(f"[-] Client disconnected: {nick}")

        except Exception as e:
            print(f"[ERROR] Processing packet: {e}")

    def safe_send(self, msg, target_addr):
        """Thread-safe message sending"""
        try:
            self.app_proto.send_message(msg, target_addr)
        except Exception as e:
            print(f"[ERROR] Sending to {target_addr}: {e}")

    def listen_loop(self):
        """Main server loop - receives and dispatches packets"""
        print(f"<> Server listening... ({self.mode.upper()} mode)")

        while self.running:
            try:
                # Receive packet from transport layer
                data, addr, msg_id = tp_recv(self.transport)

                if data and addr:
                    # Process in separate thread (non-blocking)
                    t = threading.Thread(
                        target=self.process_packet,
                        args=(data, addr),
                        daemon=True
                    )
                    t.start()

            except KeyboardInterrupt:
                print("\n<> Server shutting down...")
                self.running = False
                break
            except Exception as e:
                print(f"[ERROR] Listen loop: {e}")
                time.sleep(0.1)

    def start(self):
        """Start server"""
        try:
            self.listen_loop()
        except KeyboardInterrupt:
            print("\n<> Server stopped.")
        finally:
            self.transport.close()


if __name__ == "__main__":
    server = Server(
        host='127.0.0.1',
        port=9000,
        https_port=8443
    )
    server.start()