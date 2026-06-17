
import json
import base64
import time
import random
from enum import IntEnum
from cryptography.fernet import Fernet
from TransportProtocolApi import tp_recv


# message type
class MessageType(IntEnum):

    """Application message types"""

    HELLO = 0x01  # Connection initiation

    MODE_SELECT = 0x02  # Mode selection
    MSG = 0x03  # Chat message

    ACK_MSG = 0x04  # Message acknowledgment
    ERROR = 0x05  # Error notification

    FIN = 0x06  # Connection termination


class OperationMode:

    #Operation modes for the protocol
    DEFAULT = "default"  # No encryption, no obfuscation
    SECURE = "secure"  # AES encryption only
    OBFS = "obfs"  # XOR obfuscation only
    SECURE_OBFS = "secure_obfs"  # XOR + AES


class ConnectionState(IntEnum):
    #Connection state machine

    DISCONNECTED = 0
    HELLO_SENT = 1
    CONNECTED = 2
    MODE_SELECTED = 3
    MESSAGING = 4
    CLOSING = 5



def xor_encrypt(data: bytes, key: int = 42) -> bytes:
    #XOR obfuscation
    return bytes([b ^ key for b in data])


def xor_decrypt(data: bytes, key: int = 42) -> bytes:

    #XOR de-obfuscation

    return xor_encrypt(data, key)  # XOR is symmetric


# SECURITY LAYER

class SecurityLayer:

    #Handles encryption and obfuscation based on mode

    #  this would come from secure key exchange
    DEFAULT_SHARED_KEY = b'Umarim100alirim!Umarim100alirim!'  # Exactly 32 bytes

    def __init__(self, mode: str, shared_key: bytes = None):

        self.mode = mode
        self.xor_key = 42  # fixed XOR key

        # initialize AES
        if self._needs_aes():
            if shared_key is None:

                # Use default pre-shared key
                self.aes_key = base64.urlsafe_b64encode(self.DEFAULT_SHARED_KEY)

            else:
                self.aes_key = shared_key


            self.cipher = Fernet(self.aes_key)
        else:
            self.cipher = None
            self.aes_key = None

    def _needs_xor(self) -> bool:
        #xor obfuscation
        return self.mode in [OperationMode.OBFS, OperationMode.SECURE_OBFS]

    def _needs_aes(self) -> bool:

        #aes encryption
        return self.mode in [OperationMode.SECURE, OperationMode.SECURE_OBFS]

    def process_outgoing(self, data: bytes) -> bytes:

        #process data before sending

        result = data

        if self._needs_xor():
            result = xor_encrypt(result, self.xor_key)

        if self._needs_aes():
            result = self.cipher.encrypt(result)

        result = base64.b64encode(result)

        return result

    def process_incoming(self, data: bytes) -> bytes:

        #Process received data
        result = data


        result = base64.b64decode(result)

        if self._needs_aes():
            result = self.cipher.decrypt(result)

        if self._needs_xor():
            result = xor_decrypt(result, self.xor_key)

        return result


class AppMessage:
    #application layer message with JSON

    def __init__(self, msg_type: MessageType, payload: dict = None, msg_id: int = None):

        #Create application message

        self.type = msg_type

        self.id = msg_id if msg_id else random.randint(1000, 999999)

        self.payload = payload if payload else {}
        self.timestamp = int(time.time())

    def to_json(self) -> dict:
        #Convert message to JSON-serializable dict
        return {
            'type': int(self.type),
            'id': self.id,
            'timestamp': self.timestamp,
            'payload': self.payload
        }

    def to_bytes(self) -> bytes:
        #to seerialize message to bytes
        json_str = json.dumps(self.to_json())
        return json_str.encode('utf-8')

    @staticmethod
    def from_bytes(data: bytes):
        #Deserialize message from bytes
        json_str = data.decode('utf-8')
        msg_dict = json.loads(json_str)

        msg = AppMessage(
            msg_type=MessageType(msg_dict['type']),
            payload=msg_dict['payload'],
            msg_id=msg_dict['id']
        )
        msg.timestamp = msg_dict['timestamp']
        return msg

    def __repr__(self):
        type_name = MessageType(self.type).name
        return f"AppMessage(type={type_name}, id={self.id}, payload={self.payload})"


#APPLICATION PROTOCOL

class ApplicationProtocol:

    #Application layer protocol handler


    def __init__(self, transport, mode: str, shared_key: bytes = None):

        self.transport = transport #Transport layer instance
        self.mode = mode
        self.state = ConnectionState.DISCONNECTED
        self.security = SecurityLayer(mode, shared_key)

    def send_message(self, msg: AppMessage, dest_addr: tuple) -> bool:

        # to send application message
        try:
            # convert message to bytes
            raw_data = msg.to_bytes()

            # Apply security layer
            processed_data = self.security.process_outgoing(raw_data)

            # seend through transport layer
            from TransportProtocolApi import tp_send
            success = tp_send(self.transport, processed_data, dest_addr, msg.id)

            return success

        except Exception as e:
            return False

    def receive_message(self) -> tuple:

        #to receive app message

        try:
            # Receive from transport layer

            processed_data, addr, transport_msg_id = tp_recv(self.transport)

            if processed_data is None:
                return None, None

            # Remove security layer
            raw_data = self.security.process_incoming(processed_data)

            # Parse message
            msg = AppMessage.from_bytes(raw_data)

            return msg, addr

        except Exception as e:
            return None, None

    def send_hello(self, dest_addr: tuple) -> bool:

        #send HELLO message
        msg = AppMessage(
            msg_type=MessageType.HELLO,
            payload={'greeting': 'Hello !'}
        )
        self.state = ConnectionState.HELLO_SENT
        return self.send_message(msg, dest_addr)

    def send_mode_select(self, dest_addr: tuple) -> bool:
        #send MODE_SELECT message
        msg = AppMessage(
            msg_type=MessageType.MODE_SELECT,
            payload={'mode': self.mode}
        )
        return self.send_message(msg, dest_addr)

    def send_chat_message(self, text: str, dest_addr: tuple) -> bool:
        #to send chat message
        msg = AppMessage(
            msg_type=MessageType.MSG,
            payload={'text': text}
        )
        self.state = ConnectionState.MESSAGING

        return self.send_message(msg, dest_addr)

    def send_fin(self, dest_addr: tuple) -> bool:
        #Send FIN message

        msg = AppMessage(
            msg_type=MessageType.FIN,
            payload={'reason': 'User disconnected'}
        )

        self.state = ConnectionState.CLOSING

        return self.send_message(msg, dest_addr)


def get_message_type_name(msg_type: int) -> str:
    try:
        return MessageType(msg_type).name
    except ValueError:
        return f"UNKNOWN({msg_type})"


