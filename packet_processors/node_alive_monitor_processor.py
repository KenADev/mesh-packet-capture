import sys
import queue
import time
from threading import Thread, Lock
import meshtastic.mesh_interface
from meshtastic.protobuf import (mesh_pb2, portnums_pb2)
from packet_processors.abstract_processor import AbstractPacketProcessor
from utils import node_num_to_id, get_iso_date_string_from_timestamp


class NodeAliveMonitor(AbstractPacketProcessor):
    def __init__(self, interface, node_id,
                 callback_on_alert,
                 last_seen_threshold_seconds=None,
                 battery_threshold_percentage=None,
                 DEBUG = False):
        self.DEBUG = DEBUG
        self.interface = interface
        self._LOCK = Lock()

        if last_seen_threshold_seconds is None and battery_threshold_percentage is None:
            raise ValueError("At least one of last_seen_threshold_seconds or battery_threshold_percentage must be provided!")

        self.node_id = node_id
        self.battery_threshold_percentage = battery_threshold_percentage
        self.battery_threshold_percentage_hysteresis = 3
        self.last_seen_threshold_seconds = last_seen_threshold_seconds

        self._callback_on_alert = callback_on_alert

        self.node_last_seen = None
        self.node_last_seen_alert_active = False # initally false to avoid alert on startup

        self.node_battery_percentage = None
        self.node_battery_percentage_alert_active = False # initally false to avoid alert on startup

        self.startup_time = time.time()

        # Start Daemon Thread
        self.thread = Thread(target=self.__check_alert_thread, daemon=True)
        self.thread.start()


    def process_packet(self, packet):
        with self._LOCK:
            node_id = node_num_to_id(packet["from"])
            if node_id != self.node_id:
                return

            portNum = packet["raw"].decoded.portnum
            self.node_last_seen = packet["rxTime"]

            if self.DEBUG is True:
                print(f"Node Alive Monitor: Node {self.node_id} seen at {get_iso_date_string_from_timestamp(self.node_last_seen)}", file=sys.stderr)

            if self.battery_threshold_percentage is not None and portNum == portnums_pb2.PortNum.TELEMETRY_APP:
                if "telemetry" in packet["decoded"] and \
                "deviceMetrics" in packet["decoded"]["telemetry"] and \
                "batteryLevel" in packet["decoded"]["telemetry"]["deviceMetrics"]:
                    self.node_battery_percentage = packet["decoded"]["telemetry"]["deviceMetrics"]["batteryLevel"]
                    if self.DEBUG is True:
                        print(f"NodeAliveMonitor: Node {self.node_id} battery status received: {self.node_battery_percentage}%", file=sys.stderr)

    def __trigger_alert_callback_thread(self, alert_msg):
        try:
            # Start Daemon Thread for Callback Function
            self.thread = Thread(target=self._callback_on_alert, args=(alert_msg,), daemon=True)
            self.thread.start()
        except Exception as e:
            print("ERROR: Exception creating alert callback: ", e)


    def __check_alert_thread(self,):
        while True:
            try:
                with self._LOCK:
                    now = time.time()
                    # if self.DEBUG is True:
                    #     print(f"Checking Liveness of Node {self.node_id}...", file=sys.stderr)

                    # Check Last Seen Alert, if enabled
                    if self.last_seen_threshold_seconds is not None:
                        if self.node_last_seen is None:
                            # Node not seen yet, use script startup time
                            last_seen_time = self.startup_time
                        else:
                            # Node seen before, use last seen time
                            last_seen_time = self.node_last_seen
                        if now - last_seen_time > self.last_seen_threshold_seconds:
                            if self.node_last_seen_alert_active is False:
                                # Trigger alert..
                                self.node_last_seen_alert_active = True
                                print(f"Node {self.node_id} Last Seen Alert ACTIVE! Last seen at: {'NEVER' if self.node_last_seen is None else get_iso_date_string_from_timestamp(self.node_last_seen)})", file=sys.stderr)
                                self.__trigger_alert_callback_thread(f"⚠️ALERT⚠️ \nNode {self.node_id} was not seen since {f'Script started ({get_iso_date_string_from_timestamp(self.startup_time)})' if self.node_last_seen is None else get_iso_date_string_from_timestamp(self.node_last_seen)}")
                        else:
                            if self.node_last_seen_alert_active is True:
                                self.node_last_seen_alert_active = False
                                print(f"Node {self.node_id} Last Seen Alert DEACTIVATED (just seen)", file=sys.stderr)
                                self.__trigger_alert_callback_thread(f"✅ ALERT RESOLVED ✅\n Node {self.node_id} has just been seen again!")

                    # Check Battery Percentage, if enabled
                    if self.battery_threshold_percentage is not None:
                        if self.node_battery_percentage is None:
                            # Node battery percentage not known yet
                            pass
                        else:
                            if self.node_battery_percentage <= self.battery_threshold_percentage:
                                if self.node_battery_percentage_alert_active is False:
                                    # Trigger alert..
                                    self.node_battery_percentage_alert_active = True
                                    print(f"Node {self.node_id} Battery Percentage Alert ACTIVE ({self.node_battery_percentage}%)", file=sys.stderr)
                                    self.__trigger_alert_callback_thread(f"⚠️ ALERT ⚠️\nBATTERY of Node {self.node_id} is LOW {self.node_battery_percentage}% (below {self.battery_threshold_percentage}%)")
                            elif self.node_battery_percentage > (self.battery_threshold_percentage + self.battery_threshold_percentage_hysteresis):
                                if self.node_battery_percentage_alert_active is True:
                                    self.node_battery_percentage_alert_active = False
                                    print(f"Node {self.node_id} Battery Percentage Alert DEACTIVATED ({self.node_battery_percentage}%)", file=sys.stderr)
                                    self.__trigger_alert_callback_thread(f"✅ ALERT RESOLVED ✅\nBATTERY of Node {self.node_id} now {self.node_battery_percentage}% (over {self.battery_threshold_percentage + self.battery_threshold_percentage_hysteresis}%)")



            except Exception as e:
                print("ERROR: Exception: ", e)
            time.sleep(5)