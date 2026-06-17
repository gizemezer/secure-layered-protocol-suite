import socket
from TransportProtocol import ReliableTransport, FLAG_DATA, FLAG_SYN, FLAG_FIN
from HttpsCarrier import HTTPSCarrierServer, HTTPSCarrierClient


class TransportLayer:

    def __init__(self, mode='client', operation_mode='default',
                 host='0.0.0.0', port=9000, https_port=8443,
                 timeout=2.0, max_retries=3, loss_rate=0.0):

        self.mode = mode
        self.operation_mode = operation_mode#operation_mode: 'default', 'secure', 'obfs', or 'secure_obfs'
        self.host = host
        self.port = port
        self.https_port = https_port

        if operation_mode in ['obfs', 'secure_obfs']:
            # Https carrier
            if mode == 'server':
                self.carrier = HTTPSCarrierServer(
                    host=host,
                    port=https_port,
                    debug=False
                )
                self.carrier.start()
                self.carrier_type = 'https_server'
            else:
                server_url = f"https://{host}:{https_port}"
                self.carrier = HTTPSCarrierClient(
                    server_url=server_url,
                    timeout=timeout
                )
                self.carrier_type = 'https_client'
        else:
            # UDP carrier
            self.sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            self.sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            if mode == 'server':
                self.sock.bind((host, port))
            self.carrier = self.sock
            self.carrier_type = 'udp'



        self.reliable = ReliableTransport(
            carrier=self.carrier,
            carrier_type=self.carrier_type,
            mode=mode,
            timeout=timeout,
            max_retries=max_retries,
            loss_rate=loss_rate
        )

    def close(self):
        """Close carrier"""
        if self.carrier_type == 'udp':
            self.sock.close()



# api functions
def tp_send(transport, data, dest_addr, msg_id=0):
    """Send data through transport layer"""
    return transport.reliable.send_reliable(data, dest_addr, FLAG_DATA, msg_id)


def tp_recv(transport):
    """Receive data from transport layer"""
    return transport.reliable.recv_reliable()


def tp_send_syn(transport, dest_addr):
    """Send SYN packet"""
    return transport.reliable.send_reliable(b"", dest_addr, FLAG_SYN, msg_id=0)


def tp_send_fin(transport, dest_addr):
    """Send FIN packet"""
    return transport.reliable.send_reliable(b"", dest_addr, FLAG_FIN, msg_id=0)


