import time
import datetime
import os

from packet_processors.abstract_processor import AbstractPacketProcessor
from meshtastic import (portnums_pb2, mesh_pb2, telemetry_pb2)
from utils import (node_num_to_id, get_node_names_by_id)

class ConsolePacketProcessor(AbstractPacketProcessor):


    def __init__(self, interface):
        if "PYTHONUNBUFFERED" not in os.environ:
            os.environ["PYTHONUNBUFFERED"] = "1" # ensure smooth output without buffering
        self.interface = interface
        self.captured_packets_count = 0
        self._NODE_LAST_SEEN_MAP = {} # nodeId -> timestamp


    def process_packet(self, packet):
        meshPacket: mesh_pb2.MeshPacket = packet["raw"]
        portNum = meshPacket.decoded.portnum

        self.captured_packets_count += 1

        senderId = node_num_to_id(packet["from"])
        receiverId = node_num_to_id(packet["to"])
        sender_name_short, sender_name_long = get_node_names_by_id(self.interface, senderId)

        nodeLastSeen = self._NODE_LAST_SEEN_MAP.get(senderId, None)
        self._NODE_LAST_SEEN_MAP[senderId] = round(time.time())

        hops = meshPacket.hop_start - meshPacket.hop_limit

        # Create Log Line
        logmsg = ""
        logmsg += f"{str(self.captured_packets_count).ljust(4)} "
        logmsg += f"{datetime.datetime.now().strftime('%H:%M:%S')}  "
        # logmsg += f"CH-{str(packet['channel'] if 'channel' in packet else '??').ljust(2)} "
        logmsg += f"{portnums_pb2.PortNum.Name(portNum).ljust(16)}  "
        logmsg += f"from {str(senderId).ljust(9)} to {str(receiverId).ljust(9)}    "
        # logmsg += f"(from {senderId} to {receiverId})\t "
        logmsg += (f"{hops} hops" if hops != 0 else "DIRECT") + f" (limit {meshPacket.hop_start})    "
        if "rxSnr" in packet and "rxRssi" in packet:
            logmsg += f"{round(packet['rxSnr'], 2)} db, {round(packet['rxRssi'], 2)}dBm\t "
        logmsg += (f"{str(round(((time.time() - nodeLastSeen) / (60)))).rjust(5) }m ago  " if nodeLastSeen is not None else " FIRST SEEN ") + "\t"
        logmsg += f"{str(sender_name_short).ljust(5)} {sender_name_long}"

        # PortNum-specific additional output
        BREAK_STRING = "                ↳ "
        if portNum == portnums_pb2.PortNum.TRACEROUTE_APP:
            pass
            # logmsg +=  "\n" + ("\n".join([BREAK_STRING + line for line in get_traceroute_string(interface, packet).split("\n")]))
        elif portNum == portnums_pb2.PortNum.TEXT_MESSAGE_APP:
            logmsg += "\n" + BREAK_STRING + f"Message: '{packet['decoded']['text']}' (" + (f'Channel {meshPacket.channel})' if packet['toId'] == '^all' else 'private') + ")"
        elif portNum == portnums_pb2.PortNum.POSITION_APP:
            logmsg += "\n" + BREAK_STRING + f"Position: {packet['decoded']['position']['latitude']}, {packet['decoded']['position']['longitude']} - {str(packet['decoded']['position']['altitude'])+'m ' if 'altitude' in packet['decoded']['position'] else '' }({packet['decoded']['position']['locationSource']})"

        # if portNum == portnums_pb2.PortNum.TRACEROUTE_APP:
        #     onReceiveTraceRoute(packet)

        # if TRACEROUTE_ENABLED:
        #     if nodeLastTraced is None or (nodeLastTraced + (TRACEROUTE_NODE_MAX_EVERY_MINUTES*60) < time.time()):
        #     # Queue node for TraceRoute
        #         try:
        #             TRACEROUTE_QUEUE.put(senderId)
        #             # logmsg += (f"\n  Traceroute successfully queued for {senderId} (queue position {TRACEROUTE_QUEUE.qsize()})")
        #         except queue.Full:
        #             logmsg += (f"\n  WARN: Traceroute NOT scheduled for {senderId}: QUEUE FULL!")
        print(logmsg)

