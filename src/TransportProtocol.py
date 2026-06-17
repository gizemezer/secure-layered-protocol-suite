

import socket
import time
import random
import zlib
import threading


PROTOCOL_VERSION = 0x01
FLAG_DATA = 0x01
FLAG_ACK = 0x02
FLAG_SYN = 0x04
FLAG_FIN = 0x08
HEADER_SIZE = 20


def pack_header(ver_flags, seq, ack, payload_len, crc32, window, reserved, timestamp, msg_id):
    #Manually pack header
    header = bytearray(20)
    header[0] = ver_flags & 0xFF
    header[1] = seq & 0xFF
    header[2] = ack & 0xFF

    header[3] = (payload_len >> 8) & 0xFF
    header[4] = payload_len & 0xFF

    header[5] = (crc32 >> 24) & 0xFF
    header[6] = (crc32 >> 16) & 0xFF
    header[7] = (crc32 >> 8) & 0xFF
    header[8] = crc32 & 0xFF

    header[9] = window & 0xFF
    header[10] = reserved & 0xFF

    header[11] = (timestamp >> 24) & 0xFF
    header[12] = (timestamp >> 16) & 0xFF
    header[13] = (timestamp >> 8) & 0xFF
    header[14] = timestamp & 0xFF

    header[15] = (msg_id >> 24) & 0xFF
    header[16] = (msg_id >> 16) & 0xFF
    header[17] = (msg_id >> 8) & 0xFF
    header[18] = msg_id & 0xFF
    header[19] = 0


    return bytes(header)


def unpack_header(header):
    #unpack header from exactly 20 bytes
    if len(header) < 20:
        raise ValueError(f"Header too short: {len(header)} < 20")

    ver_flags = header[0]
    seq = header[1]
    ack = header[2]
    payload_len = (header[3] << 8) | header[4]

    crc32 = (header[5] << 24) | (header[6] << 16) | (header[7] << 8) | header[8]
    window = header[9]
    reserved = header[10]

    timestamp = (header[11] << 24) | (header[12] << 16) | (header[13] << 8) | header[14]
    msg_id = (header[15] << 24) | (header[16] << 16) | (header[17] << 8) | header[18]

    return ver_flags, seq, ack, payload_len, crc32, window, reserved, timestamp, msg_id



def build_packet(flags, seq, ack, payload, msg_id=0):
    #Build  packet
    payload_len = len(payload)
    window_size = 1
    reserved = 0
    timestamp = int(time.time())

    ver_flags = (PROTOCOL_VERSION << 4) | (flags & 0x0F)

    #CRC32 = 0 first
    header_without_crc = pack_header(ver_flags, seq, ack, payload_len, 0,
                                     window_size, reserved, timestamp, msg_id)

    # Calculate CRC32
    data_for_crc = header_without_crc[:5] + header_without_crc[9:] + payload
    crc32_value = zlib.crc32(data_for_crc) & 0xFFFFFFFF


    header = pack_header(ver_flags, seq, ack, payload_len, crc32_value,
                         window_size, reserved, timestamp, msg_id)

    return header + payload


def parse_packet(data):

    #Parse the packet
    if len(data) < HEADER_SIZE:
        raise ValueError(f"Packet too short: {len(data)} < {HEADER_SIZE}")

    header = data[:HEADER_SIZE]

    ver_flags, seq, ack, payload_len, crc32_received, window, reserved, timestamp, msg_id = \
        unpack_header(header)

    version = (ver_flags >> 4) & 0x0F

    flags = ver_flags & 0x0F

    payload = data[HEADER_SIZE:]

    if len(payload) != payload_len:
        raise ValueError(f"Payload length mismatch: expected {payload_len}, got {len(payload)}")


    data_for_crc = header[:5] + header[9:] + payload

    crc32_calculated = zlib.crc32(data_for_crc) & 0xFFFFFFFF
    checksum_valid = (crc32_received == crc32_calculated)
    # checksum_valid = False#bu test için yerleştirildi
    return {
        'flags': flags,
        'seq': seq,
        'ack': ack,
        'payload': payload,
        'msg_id': msg_id,
        'timestamp': timestamp,
        'checksum_valid': checksum_valid,
        'version': version
    }



class ClientState:
   #State tracking for each client

    def __init__(self):
        self.expected_seq = 0  # Expected sequence number from this client
        self.last_ack_sent = -1  # Last ACK sent to this client


class ReliableTransport:

    #Stop-and-Wait ARQ Implementation

    def __init__(self, carrier, carrier_type='udp', mode='client',
                 timeout=0.5, max_retries=3, loss_rate=0.0):
        #paket kaybı testi için aşağıdaki
    # def __init__(self, carrier, carrier_type='udp', mode='client',
    #                  timeout=0.5, max_retries=3, loss_rate=0.2):


        self.carrier = carrier
        self.carrier_type = carrier_type
        self.mode = mode
        self.timeout = timeout
        self.max_retries = max_retries
        self.loss_rate = loss_rate

        # Single sequence counter
        self.seq_num = 0  # For client mode

        # Per-client staate tracking
        self.client_states = {}
        self.state_lock = threading.Lock()

    def  _get_client_state(self, client_addr):
        #create state for a client
        with self.state_lock:

            if client_addr not in self.client_states:
                self.client_states[client_addr] = ClientState()
            return self.client_states[client_addr]

    def _simulate_loss(self):
          # to simulate packet loss
        return random.random() < self.loss_rate

    def _send_packet_via_carrier(self, packet, dest_addr):
        #Send packet using appropriate carrier

        if self.carrier_type == 'udp':
            self.carrier.sendto(packet, dest_addr)
        elif self.carrier_type == 'https_client':
            self.carrier.send(packet)
        elif self.carrier_type == 'https_server':
            self.carrier.send_to_client(packet, dest_addr)
        else:
            raise ValueError(f"Unknown carrier type: {self.carrier_type}")

    def _recv_packet_via_carrier(self, timeout_override=None):
        #Receive packet using the carrier
        actual_timeout = timeout_override if timeout_override is not None else self.timeout

        if self.carrier_type == 'udp':
            # Set socket timeout temporarily
            old_timeout = self.carrier.gettimeout()
            self.carrier.settimeout(actual_timeout)
            try:
                result = self.carrier.recvfrom(65535)
                return result
            finally:
                self.carrier.settimeout(old_timeout)

        elif self.carrier_type == 'https_client':
            packet = self.carrier.recv(timeout=actual_timeout)
            if packet:
                return packet, None
            else:
                raise socket.timeout("No data received")

        elif self.carrier_type == 'https_server':
            packet, client_addr = self.carrier.recv_from_client(timeout=actual_timeout)
            if packet:
                return packet, client_addr
            else:
                raise socket.timeout("No data received")
        else:
            raise ValueError(f"Unknown carrier type: {self.carrier_type}")

    def send_reliable(self, data, dest_addr, flags=FLAG_DATA, msg_id=0):

        # to send data reliably

        if self.mode == 'server':
            client_state = self._get_client_state(dest_addr)
            # Server use seq=0
            seq_to_use = 0
        else:
            # client use own sequence counter
            seq_to_use = self.seq_num

        packet = build_packet(flags, seq_to_use, 0, data, msg_id)

        for attempt in range(self.max_retries + 1):
            # print(f"[ARQ] Retransmitting packet(Attempt {attempt}/{self.max_retries}) | Seq: {seq_to_use}")
            if self._simulate_loss():
                # print(f"[SIMULATED LOSS] Packet dropped for testing! Seq: {seq_to_use}")
                time.sleep(self.timeout)
                continue

            # Send packet
            # print(f"[SEND] Packet sent to carrier | Seq: {seq_to_use} | Size: {len(packet)} bytes")
            self._send_packet_via_carrier(packet, dest_addr)

            # Wait for ACK
            try:
                ack_data, addr = self._recv_packet_via_carrier()
                # print(f"[RECV] ACK received for Seq: {seq_to_use}")
                try:
                    ack_pkt = parse_packet(ack_data)
                except ValueError:
                    continue

                if not ack_pkt['checksum_valid']:
                    continue

                # to check ack messaging
                if (ack_pkt['flags'] & FLAG_ACK) and ack_pkt['ack'] == seq_to_use:
                    # success
                    if self.mode == 'client':
                        self.seq_num = (self.seq_num + 1) % 256
                    return True

            except socket.timeout:
                # print(f"[TIMEOUT] No ACK received for Seq: {seq_to_use} within {self.timeout}s")
                continue
            except Exception as e:
                continue

        return False

    def recv_reliable(self):

        #Receive data reliably

        try:
            packet_data, addr = self._recv_packet_via_carrier(timeout_override=1.0)

            try:
                pkt = parse_packet(packet_data)
            except ValueError:
                return None, None, None

            if not pkt['checksum_valid']:
                print(f"[ERROR] Checksum failure! Packet corrupted, discarding Seq: {pkt['seq']}")
                return None, None, None

            # to prper-client sequence tracking
            if self.mode == 'server':
                client_state = self._get_client_state(addr)

                if pkt['seq'] == client_state.expected_seq:
                    # accept the  packet

                    # Send ACK
                    ack_packet = build_packet(FLAG_ACK, 0, pkt['seq'], b"")
                    self._send_packet_via_carrier(ack_packet, addr)

                    # Update expected sequence for this client
                    client_state.expected_seq = (client_state.expected_seq + 1) % 256
                    client_state.last_ack_sent = pkt['seq']

                    return pkt['payload'], addr, pkt['msg_id']
                else:
                    # OUT OF ORDER - Send duplicate ACK
                    if client_state.last_ack_sent >= 0:
                        ack_packet = build_packet(FLAG_ACK, 0, client_state.last_ack_sent, b"")
                        self._send_packet_via_carrier(ack_packet, addr)
                    return None, None, None

            #to client mode
            else:
                # Client expects server to send seq=0
                ack_packet = build_packet(FLAG_ACK, 0, pkt['seq'], b"")
                self._send_packet_via_carrier(ack_packet, addr)
                return pkt['payload'], addr, pkt['msg_id']

        except socket.timeout:
            return None, None, None
        except Exception as e:
            return None, None, None



def get_flag_names(flags):
    """Get to flag names"""
    names = []
    if flags & FLAG_DATA: names.append("DATA")
    if flags & FLAG_ACK: names.append("ACK")
    if flags & FLAG_SYN: names.append("SYN")
    if flags & FLAG_FIN: names.append("FIN")
    return ",".join(names) if names else "NONE"