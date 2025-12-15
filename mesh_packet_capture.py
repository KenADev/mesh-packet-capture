import os, sys
import datetime, time
import base64
import queue
import json
import meshtastic
import meshtastic.tcp_interface
import meshtastic.serial_interface
import meshtastic.mesh_interface
import google.protobuf
from meshtastic import (portnums_pb2, mesh_pb2, telemetry_pb2)
from pubsub import pub
from meshtastic.util import (message_to_json, )
from utils import (node_num_to_id, node_id_to_num)
from packet_processors.abstract_processor import AbstractPacketProcessor

class MeshPacketCapture:


    def __init__(self, interface: meshtastic.mesh_interface.MeshInterface):
        self.interface = interface
        if interface is None:
            raise ValueError("MeshPacketCapture: Interface cannot be None!")
        self.self_node_info = interface.getMyNodeInfo()
        if self.self_node_info is None:
            raise ValueError("Could not obtain my own node info from interface!")
        self.self_node_id = self.self_node_info ['user']['id']

        self.__print_self_node_info()

        pub.subscribe(self.__on_connection_established, "meshtastic.connection.established")
        pub.subscribe(self.__on_connection_lost, "meshtastic.connection.lost")

        self._CAPTURE_BACKENDS: list[AbstractPacketProcessor] = []


    def attach_capture_backend(self, backend: AbstractPacketProcessor,):
        self._CAPTURE_BACKENDS.append(backend)

    def start_capture(self, sender_id_exclusion_list=[]):
        # Exclude self as sender
        self.sender_id_exclusion_list = set([*sender_id_exclusion_list, self.self_node_id])

        # Subscribe to all messages
        pub.subscribe(self.process_packets_callback, "meshtastic.receive")


    def process_packets_callback(self, packet: dict, interface: meshtastic.mesh_interface.MeshInterface):
        meshPacket: mesh_pb2.MeshPacket = packet["raw"]
        if node_num_to_id(getattr(meshPacket, "from")) in self.sender_id_exclusion_list:
            return False

        for backend in self._CAPTURE_BACKENDS:
            try:
                backend.process_packet(packet)
            except Exception as e:
                print(f"ERROR BACKEND PROCESSING for {backend.__class__.__name__}:", e, file=sys.stderr)

    def main_loop(self):
        while True:
            time.sleep(10)

    def __print_self_node_info(self,):
        nodeinfo_self = "####### MY NODE INFO #######\n"
        nodeinfo_self += f"Node Id: {self.self_node_info['user']['id']}"+"\n"
        nodeinfo_self += f"Node Num: {self.self_node_info['num']}"+"\n"
        nodeinfo_self += f"Name: [{self.self_node_info['user']['shortName']}] {self.self_node_info['user']['longName']}\n"
        nodeinfo_self += "###########################"+"\n"
        print(nodeinfo_self)

    def __on_connection_established(self, interface: meshtastic.mesh_interface.MeshInterface, topic=pub.AUTO_TOPIC):
        print("CONNECTED!", file=sys.stderr)

    def __on_connection_lost(self, interface: meshtastic.mesh_interface.MeshInterface, topic=pub.AUTO_TOPIC):
        print("WARNING: DISCONNECTED!", file=sys.stderr)
        print("EXITING... FOR RETRY...")
        exit(77)

    @classmethod
    def create_interface(cls, hostname=None, serial_device=None) -> meshtastic.mesh_interface.MeshInterface:
        # TODO: Bluetooth Interface
        if hostname is not None and serial_device is not None:
            raise ValueError("Only one of host_ip or serial_device can be provided!")
        if hostname is not None:
            print(f"Connecting via TCP at {hostname} ...", file=sys.stderr)
            interface = meshtastic.tcp_interface.TCPInterface(hostname=hostname)
        else:
            if serial_device is None:
                print(f"Attempting to connect via Serial auto-detection ... ")
            else:
                print(f"Connecting via Serial at {serial_device} ... ")
            interface: meshtastic.mesh_interface.MeshInterface = meshtastic.serial_interface.SerialInterface(devPath=serial_device)
        if interface is None:
            raise ValueError("Could not create Meshtastic interface!")
        return interface

