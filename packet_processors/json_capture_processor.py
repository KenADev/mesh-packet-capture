import time
import datetime
import os, sys

from packet_processors.abstract_processor import AbstractPacketProcessor
from meshtastic import (portnums_pb2, mesh_pb2, telemetry_pb2)
from utils import (node_num_to_id, get_node_names_by_id, recursive_msg_to_json)
import json

class JsonFileCapturePacketProcessor(AbstractPacketProcessor):
    def __init__(self, log_directory="./logs", file_name="capture.json", add_datetime_prefix=True, DEBUG=False):

        self.captured_packets_count = 0

        if add_datetime_prefix is True:
            file_name = datetime.datetime.now().strftime('%Y-%m-%d_%H.%M.%S') + "_" + file_name

        log_directory_absolute = os.path.abspath(log_directory)
        if os.path.exists(log_directory_absolute) is False:
            os.mkdir(log_directory_absolute)
        self.file_path_abs = os.path.join(log_directory_absolute, file_name)

        self.DEBUG = DEBUG

        print(f"Writing JSON Capture to: {self.file_path_abs}", file=sys.stderr)
        self.fp = open(self.file_path_abs, "w", encoding="utf-8")

        # Begin File
        self.__write("[")

    def process_packet(self, packet):
        try:
            rPacket = recursive_msg_to_json(packet)
            if self.DEBUG is True:
                print("--- PACKET ---", file=sys.stderr)
                print(packet, file=sys.stderr)
                print("--- PACKET TO JSON ---", file=sys.stderr)
                print(json.dumps(rPacket, indent=2), file=sys.stderr)
                print()
            jdump = json.dumps({"CAP_ID": self.captured_packets_count, "TIMESTAMP": round(time.time()), "PACKET": (rPacket),}, indent = 2)
            self.__write( (",\n" if self.captured_packets_count != 0 else "" ) + jdump )
            self.captured_packets_count += 1

        except TypeError as e:
            print("ERROR: TYPE ERROR WHILE JSON-PARSING PAYLOAD:", packet, file=sys.stderr)
            raise e
        except Exception as e:
            print("ERROR: EXCEPTION ERROR: ", e, file=sys.stderr)
            raise e
        return True

    def __write(self, writestr: str):
        self.fp.write(writestr)
        self.fp.flush()

    # destructor: end and close file
    def __del__(self):
        self.__write("]")
        self.fp.close()
        print(f"Closed JSON capture file: {self.file_path_abs}", file=sys.stderr)
