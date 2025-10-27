import time
import datetime
import os
import google.protobuf
from packet_processors.abstract_processor import AbstractPacketProcessor
from meshtastic import (portnums_pb2, mesh_pb2, telemetry_pb2)
from utils import (node_num_to_id, get_node_names_by_id)

class TraceRouteConsolePacketProcessor(AbstractPacketProcessor):


    def __init__(self, interface, indentation=0):
        if "PYTHONUNBUFFERED" not in os.environ:
            os.environ["PYTHONUNBUFFERED"] = "1" # ensure smooth output without buffering
        self.interface = interface
        self.indentation = indentation


    def process_packet(self, packet):
        portNum = packet["raw"].decoded.portnum

        if portNum != portnums_pb2.PortNum.TRACEROUTE_APP:
            return False

        UNK_SNR = -128 # Value representing unknown SNR

        routeDiscovery = mesh_pb2.RouteDiscovery()
        routeDiscovery.ParseFromString(packet["decoded"]["payload"])
        asDict = google.protobuf.json_format.MessageToDict(routeDiscovery)

        fwdRouteStr = ""
        backRouteStr = ""

        fwdRouteStr = (node_num_to_id(packet["to"]) or f"{packet['to']:08x}") + f" [{get_node_names_by_id(self.interface, node_num_to_id(packet['to']))[0]}]" # Start with destination of response
        # SNR list should have one more entry than the route, as the final destination adds its SNR also
        lenTowards = 0 if "route" not in asDict else len(asDict["route"])
        snrTowardsValid = "snrTowards" in asDict and len(asDict["snrTowards"]) == lenTowards + 1
        if lenTowards > 0: # Loop through hops in route and add SNR if available
            for idx, nodeNum in enumerate(asDict["route"]):
                fwdRouteStr += " --> " + (node_num_to_id(nodeNum) or f"{nodeNum:08x}") \
                        + f" [{get_node_names_by_id(self.interface, node_num_to_id(nodeNum))[0]}] (" + (str(asDict["snrTowards"][idx] / 4) if snrTowardsValid and asDict["snrTowards"][idx] != UNK_SNR else "?") + "dB)"
        # End with origin of response
        fwdRouteStr += " --> " + (node_num_to_id(packet["from"]) or f"{packet['from']:08x}") \
                + f" [{get_node_names_by_id(self.interface, node_num_to_id(packet['from']))[0]}]" + " (" + (str(asDict["snrTowards"][-1] / 4) if snrTowardsValid and asDict["snrTowards"][-1] != UNK_SNR else "?") + "dB)"

        ### BACKWARD
        # Only if hopStart is set and there is an SNR entry (for the origin) it's valid, even though route might be empty (direct connection)
        lenBack = 0 if "routeBack" not in asDict else len(asDict["routeBack"])
        backValid = "hopStart" in packet and "snrBack" in asDict and len(asDict["snrBack"]) == lenBack + 1
        if backValid:
            backRouteStr = (node_num_to_id(packet["from"]) or f"{packet['from']:08x}") + f" [{get_node_names_by_id(self.interface, node_num_to_id(packet['from']))[0]}]" # Start with origin of response

            # NOTE: Node is not added to route_list here, as it would be a duplicate!

            if lenBack > 0: # Loop through hops in routeBack and add SNR if available
                for idx, nodeNum in enumerate(asDict["routeBack"]):
                    backRouteStr += " --> " + (node_num_to_id(nodeNum) or f"{nodeNum:08x}") \
                            + f" [{get_node_names_by_id(self.interface, node_num_to_id(nodeNum))[0]}]" + " (" + (str(asDict["snrBack"][idx] / 4) if asDict["snrBack"][idx] != UNK_SNR else "?") + "dB)"
            # End with destination of response (us)
            backRouteStr += " --> " + (node_num_to_id(packet["to"]) or f"{packet['to']:08x}") \
                    + f" [{get_node_names_by_id(self.interface, node_num_to_id(packet['to']))[0]}]" + " (" + (str(asDict["snrBack"][-1] / 4) if asDict["snrBack"][-1] != UNK_SNR else "?") + "dB)"

        output = ""
        if self.indentation == 0:
            output += "RECEIVED TRACEROUTE: \n"
        output += f"Forward Route:  {fwdRouteStr}" + "\n"
        output += f"Backward Route: {backRouteStr}"
        if self.indentation != 0:
            output = ("\n".join([(" "*self.indentation) + "↳ " + line for line in output.split("\n")]))
        print(output)

