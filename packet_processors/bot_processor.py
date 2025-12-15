import time
import datetime
import os

from packet_processors.abstract_processor import AbstractPacketProcessor
from meshtastic import (portnums_pb2, mesh_pb2, channel_pb2)
from utils import (get_iso_date_string, node_num_to_id, get_node_names_by_id, get_node_names_by_num)

class BotPacketProcessor(AbstractPacketProcessor):



    def __init__(self, interface, debug=False):
        self.interface = interface
        self.RESPONSE_TO_REQUEST_MSG_ID_MAP = {
            # respMsgId: reqMstId
        }
        self.supported_message_types = {
            "/INFO": ("INFO_REQUEST", "Infos zu Funktionen", self.__handle_info_request),
            "/PING": ("PING_REQUEST", "Sende PONG zurück (Echo)", self.__handle_ping_request),
            }
        self.my_node_info = self.interface.getMyNodeInfo()
        self.DEBUG = debug


    def process_packet(self, packet):
        meshPacket: mesh_pb2.MeshPacket = packet["raw"]

        # Only respond to TEXT_MESSAGE_APP
        portNum = packet["raw"].decoded.portnum
        if portNum != portnums_pb2.PortNum.TEXT_MESSAGE_APP:
            if self.DEBUG: print(f"Ignored PortNum: {portnums_pb2.PortNum.Name(portNum)}\t from {packet['fromId']} {getattr(meshPacket, 'from')} (hops: {meshPacket.hop_start - meshPacket.hop_limit} / limit {meshPacket.hop_start})")
            return

        receivedMsg = meshPacket.decoded.payload.decode("utf-8")
        requestType = None
        if receivedMsg not in self.supported_message_types:
            # Reply to Messages via Private Chat, that are not known commands...
            if packet['toId'] == self.my_node_info['user']['id']:
                iAmBotMsg = "Hallo, ich bin ein Bot! 🤖\nSende mir /INFO für mehr Informationen!\n---\n"
                iAmBotMsg += "Hello, I am a bot! 🤖\nSend /INFO for more information!"
                self.__send_reply_text(packet, iAmBotMsg, self.interface)
            return False

        requestType, requestTypeInfo, requestHandlerFunc = self.supported_message_types.get(receivedMsg)
        node_info = get_node_names_by_num(self.interface, getattr(meshPacket, 'from'))

        if self.DEBUG:
            print(f"---- RECEIVED {requestType} ----\n{packet}\n----- END PACKET ----\n\n\n")
        self.__log_received_packet(packet, requestType)

        responseMsgText = requestHandlerFunc(packet)

        sentPacketId = self.__send_reply_text(packet, responseMsgText, self.interface)
        self.RESPONSE_TO_REQUEST_MSG_ID_MAP[sentPacketId] = meshPacket.id

    def __send_reply_text(self, reqPacket: dict, replyText: str, interface) -> int:
        reqMeshPacket: mesh_pb2.MeshPacket = reqPacket["raw"]
        xtra_attr = {}
        isPrivateMessage = (reqPacket['toId'] != '^all')
        if isPrivateMessage is False:
            # Message was in channel, send back to channel
            print(get_iso_date_string(), f"[{reqMeshPacket.id}]", f"Replying to {reqPacket['fromId']} via Channel #{reqMeshPacket.channel}")
            xtra_attr["channelIndex"] = reqMeshPacket.channel
        else:
            # Message was private, send back private
            print(get_iso_date_string(), f"[{reqMeshPacket.id}]", f"Replying to #{reqPacket['fromId']} directly")
            xtra_attr["destinationId"] = reqPacket['fromId']

        sentPacket = interface.sendData(
            replyText.encode("utf-8"),
            wantAck=True,
            portNum = portnums_pb2.PortNum.TEXT_MESSAGE_APP,
            replyId = reqMeshPacket.id,
            onResponse=self.on_receive_response_ack,
            onResponseAckPermitted=True,
            **xtra_attr
            )
        return sentPacket.id

    def __handle_info_request(self, _: dict) -> str:
        responseMsgText = "🤖 Bot Funktionen 🤖"
        for reqTypeKey, reqTypeVal in self.supported_message_types.items():
            responseMsgText += "\n"+ f"{reqTypeKey} - {reqTypeVal[1]}"
        return responseMsgText

    def __handle_ping_request(self, packet: dict, ) -> str:
        meshPacket: mesh_pb2.MeshPacket = packet["raw"]

        node_shortName, node_longName = get_node_names_by_num(self.interface, getattr(meshPacket, 'from'))
        # node_shortName = node_info["user"]["shortName"] if node_info is not None and "shortName" in node_info["user"] else None
        # node_longName =  node_info["user"]["longName"] if node_info is not None and "longName" in node_info["user"] else None

        pong_msg_prefix = f"PONG!"
        pong_attr = {}
        pong_attr["Sender"] = f"{packet['fromId']}" + (f" [{node_shortName}]" if node_shortName is not None else "") + (f" {node_longName}" if node_longName is not None else "")
        if meshPacket.rx_snr is not None:
            pong_attr["RxSNR"] = round(meshPacket.rx_snr, 4)
        if meshPacket.rx_rssi is not None:
            pong_attr["RxRSSI"] = round(meshPacket.rx_rssi, 4)
        if meshPacket.hop_start is not None and meshPacket.hop_limit is not None:
            pong_attr["Hops"] = f"{meshPacket.hop_start - meshPacket.hop_limit} (limit {meshPacket.hop_start})"
        pong_msg = pong_msg_prefix
        if len(pong_attr) > 0:
            pong_msg = pong_msg_prefix + "\n" + ("\n".join([f"{k}: {v}" for k, v in pong_attr.items()]))
        return pong_msg

    def __log_received_packet(self, packet, requestType):
        meshPacket: mesh_pb2.MeshPacket = packet["raw"]
        isPrivateMessage = (packet['toId'] != '^all')
        node_shortName, node_longName = get_node_names_by_num(self.interface, getattr(meshPacket, 'from'))
        dt = get_iso_date_string()
        print(dt, f"[{meshPacket.id}]", f"Received {requestType} from {packet['fromId']} ({getattr(meshPacket, 'from')})")
        print(dt, f"[{meshPacket.id}]", f"  Name [{node_shortName}] {node_longName}")
        if isPrivateMessage:
            print(dt, f"[{meshPacket.id}]", f"  Via Private Message")
        else:
            chanInfo: channel_pb2.Channel = self.interface.localNode.getChannelByChannelIndex(meshPacket.channel)
            print(dt, f"[{meshPacket.id}]", f"  Channel #{meshPacket.channel} "+ (f"{chanInfo.settings.name} ({channel_pb2.Channel.Role.Name(chanInfo.role)})" if chanInfo.role != channel_pb2.Channel.Role.PRIMARY else f"PRIMARY"))
        print(dt, f"[{meshPacket.id}]", f"  Hops {meshPacket.hop_start - meshPacket.hop_limit} (limit {meshPacket.hop_start})")
        print(dt, f"[{meshPacket.id}]", f"  RxSNR {round(meshPacket.rx_snr, 4)}, RxRSSI {round(meshPacket.rx_rssi, 4)}")

    def on_receive_response_ack(self, packet: dict):
        meshPacket: mesh_pb2.MeshPacket = packet["raw"]

        portNum = meshPacket.decoded.portnum
        if portNum != portnums_pb2.PortNum.ROUTING_APP or meshPacket.priority != mesh_pb2.MeshPacket.Priority.ACK:
            return

        pongId = meshPacket.decoded.request_id
        if pongId is None or pongId not in self.RESPONSE_TO_REQUEST_MSG_ID_MAP:
            return

        routingPacket: mesh_pb2.Routing = mesh_pb2.Routing.FromString(meshPacket.decoded.payload)
        if routingPacket.error_reason == mesh_pb2.Routing.Error.NONE:
            print(get_iso_date_string(), f"[{self.RESPONSE_TO_REQUEST_MSG_ID_MAP[pongId]}]", f"Message was Acknowledged!")
        else:
            print(get_iso_date_string(), f"[{self.RESPONSE_TO_REQUEST_MSG_ID_MAP[pongId]}]", f"WARNING: Message Acknowledgement failed: {mesh_pb2.Routing.Error.Name(routingPacket.error_reason)}")

        self.RESPONSE_TO_REQUEST_MSG_ID_MAP.pop(pongId, None) # remove from dict

        # if self.DEBUG:
        #     print(packet)
        #     print("---")
        #     print(message_to_json(mesh_pb2.Routing.FromString(meshPacket.decoded.payload)))