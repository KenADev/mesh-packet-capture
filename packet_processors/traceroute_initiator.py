import sys
import queue
import time
from threading import Thread
import meshtastic.mesh_interface
from meshtastic.protobuf import (mesh_pb2, portnums_pb2)
from packet_processors.abstract_processor import AbstractPacketProcessor
from utils import node_num_to_id, get_node_names_by_id

"""
Reads incoming packet stream and selects packets for tracerouting.
Does NOT process traces!
"""
class TraceRouteInitiator(AbstractPacketProcessor):
    def __init__(self, interface, queue_size=20, traceroute_node_max_every_seconds=(5*60), traceroute_min_interval_seconds = 35, DEBUG = False ):
        self.DEBUG = DEBUG

        self.interface = interface
        self.queue = queue.Queue(maxsize=queue_size)
        self.traceroute_node_max_every_seconds = traceroute_node_max_every_seconds
        self.traceroute_min_interval_seconds = traceroute_min_interval_seconds

        self.node_last_traced_map = {} # nodeId -> timestamp

        # Start Daemon Thread
        self.thread = Thread(target=self.__queue_worker_thread, daemon=True)
        self.thread.start()


    def process_packet(self, packet):
        node_id = node_num_to_id(packet["from"])
        node_last_traced = self.node_last_traced_map.get(node_id, None)

        if node_last_traced is None or (node_last_traced + (self.traceroute_node_max_every_seconds) < time.time()):
            self.__add_to_queue(node_id)
            self.node_last_traced_map[node_id] = round(time.time())

    def __add_to_queue(self, node_id: str) -> bool:
        try:
            self.queue.put(node_id)
            return True
        except queue.Full:
           print(f"WARN: Traceroute NOT scheduled for {node_id}: QUEUE FULL!", file=sys.stderr)
        return False

    def __send_traceroute(self, interface: meshtastic.mesh_interface.MeshInterface, node_id: str):
        r = mesh_pb2.RouteDiscovery()
        interface.sendData(
            r,
            destinationId=node_id,
            portNum=portnums_pb2.PortNum.TRACEROUTE_APP,
            wantResponse=True,
            channelIndex=0,
            hopLimit=7,
        )

    def __queue_worker_thread(self,):
        last_traceroute_sent_timestamp = 0
        while True:
            if self.DEBUG is True:
                print(f"QUEUE WORKER ACTIVE! (Queue-Size: {self.queue.qsize()})", file=sys.stderr)
            try:
                if last_traceroute_sent_timestamp < (time.time() - self.traceroute_min_interval_seconds):
                    node_id = self.queue.get_nowait()
                    node_name_short, node_name_long = get_node_names_by_id(self.interface, node_id)
                    print(f" >> {self.__class__.__name__} Worker: Sending Traceroute to {node_id} [{node_name_short}] {node_name_long} ... (Queue-Size: {self.queue.qsize()})", file=sys.stderr)
                    self.__send_traceroute(self.interface, node_id)
                    last_traceroute_sent_timestamp = time.time()
                    self.node_last_traced_map[node_id] = round(time.time()) #update with actual trace time

            except queue.Empty:
                pass
            except Exception as e:
                print("ERROR: Exception: ", e)
            time.sleep(5)