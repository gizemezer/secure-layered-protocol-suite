
from flask import Flask, request, jsonify
import requests
import threading
import queue
import time
import urllib3
import uuid


urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)


# HTTPS SERVER

class HTTPSCarrierServer:

    #HTTPS Server for OBFS modes


    def __init__(self, host='0.0.0.0', port=8443, debug=False):

        self.host = host
        self.port = port
        self.debug = debug

        self.app = Flask(__name__)


        self.client_queues = {}
        self.queue_lock = threading.Lock()

        # Map client_id to IP
        self.client_info = {}

        self.received_buffer = queue.Queue()

        self._setup_routes()
        self.server_thread = None

    def _setup_routes(self):
        #Setup Flask routes

        @self.app.route('/api/send', methods=['POST'])
        def receive_packet():

            #cilient sends packet to server

            packet = request.data
            client_ip = request.remote_addr

            # Get  client_id from header
            client_id = request.headers.get('X-Client-ID', None)

            if not client_id:
                # first request
                client_id = str(uuid.uuid4())

            # to store client info
            with self.queue_lock:
                if client_id not in self.client_info:
                    self.client_info[client_id] = client_ip
                    print(f"[HTTPS] New client registered: {client_id[:8]} from {client_ip}")


            self.received_buffer.put((packet, client_id))

            return jsonify({
                "status": "ok",
                "size": len(packet),
                "client_id": client_id
            }), 200

        @self.app.route('/api/recv', methods=['GET'])
        def send_packet():

            #Client polls for packets

            client_id = request.headers.get('X-Client-ID', None)

            if not client_id:
                return jsonify({"error": "Missing X-Client-ID header"}), 400

            # Get or create queue for this client
            with self.queue_lock:
                if client_id not in self.client_queues:
                    self.client_queues[client_id] = queue.Queue()
                    print(f"[HTTPS] Created queue for client: {client_id[:8]}")
                client_queue = self.client_queues[client_id]

            # Try to get packet
            try:
                packet = client_queue.get(timeout=0.05)
                return packet, 200, {'Content-Type': 'application/octet-stream'}
            except queue.Empty:
                return b"", 204  # no Content

        @self.app.route('/api/status', methods=['GET'])
        def status():


            return jsonify({
                "status": "running",
                "clients": len(self.client_queues),
                "buffer_size": self.received_buffer.qsize()

            }), 200

    def start(self):
        #to start Flask server

        def run_server():
            self.app.run(
                host=self.host,
                port=self.port,
                ssl_context='adhoc',
                debug=self.debug,
                use_reloader=False
            )

        self.server_thread = threading.Thread(target=run_server, daemon=True)
        self.server_thread.start()
        time.sleep(2)
        print(f"[HTTPS] Server started on {self.host}:{self.port}")

    def send_to_client(self, packet: bytes, client_id: str):

        #queue packet for client

        with self.queue_lock:
            if client_id not in self.client_queues:
                self.client_queues[client_id] = queue.Queue()
                print(f"[HTTPS] Auto-created queue for {client_id[:8]}")

            self.client_queues[client_id].put(packet)

    def recv_from_client(self, timeout=None):

        #to receive packet froom any client

        try:
            packet, client_id = self.received_buffer.get(timeout=timeout)

            return packet, client_id
        except queue.Empty:
            return None, None



# HTTPS CLIENT

class HTTPSCarrierClient:

    def __init__(self, server_url: str, timeout=5.0):
        self.server_url = server_url.rstrip('/')
        self.timeout = timeout
        self.session = requests.Session()
        self.session.verify = False

        # geenerate unique client_id
        self.client_id = str(uuid.uuid4())
        print(f"[HTTPS Client] ID: {self.client_id[:8]}")

    def send(self, packet: bytes) -> bool:
        #to send packet
        try:
            url = f"{self.server_url}/api/send"

            headers = {
                'X-Client-ID': self.client_id
            }

            response = self.session.post(
                url,
                data=packet,
                headers=headers,
                timeout=self.timeout,
                verify=False
            )

            if response.status_code == 200:
                # Server may return client_id in response
                resp_data = response.json()

                if 'client_id' in resp_data and not hasattr(self, 'registered'):

                    self.client_id = resp_data['client_id']
                    self.registered = True
                return True
            return False

        except Exception as e:
            print(f"[HTTPS Client] Send error: {e}")
            return False

    def recv(self, timeout=None) -> bytes:
        #to receive packet with client_id header
        try:
            url = f"{self.server_url}/api/recv"

            headers = {
                'X-Client-ID': self.client_id
            }

            response = self.session.get(
                url,
                headers=headers,
                timeout=timeout if timeout else self.timeout,
                verify=False
            )

            if response.status_code == 200:
                return response.content
            elif response.status_code == 204:
                return None
            return None

        except requests.exceptions.Timeout:
            return None
        except Exception as e:
            return None

    def check_status(self) -> dict:
        #for check server status
        try:
            url = f"{self.server_url}/api/status"

            response = self.session.get(url, timeout=2.0, verify=False)
            if response.status_code == 200:
                return response.json()
            return None
        except:
            return None



def create_https_server(host='0.0.0.0', port=8443, auto_start=True):
    server = HTTPSCarrierServer(host=host, port=port)
    if auto_start:
        server.start()
    return server


def create_https_client(server_url="https://127.0.0.1:8443", timeout=5.0):
    return HTTPSCarrierClient(server_url=server_url, timeout=timeout)